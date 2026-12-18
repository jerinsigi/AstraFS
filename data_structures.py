"""
Custom Data Structures for the Local Computer File Manager System.

Explicitly implements:
1. SinglyLinkedList (custom ListNode + head pointer, insert, delete, to_list)
2. DirectedGraph (Adjacency List of Node vertices & directed edges with cycle-safe BFS/DFS)
3. NavigationStack (custom StackNode + top pointer, push, pop, peek, get_path)
4. AZLookupIndex (fixed-size 26-slot [None] * 26 array mapping 'a'-'z' to linked list buckets)

Operates directly on real files and directories on the user's computer.
"""

from __future__ import annotations
from dataclasses import dataclass
import json
import os
import shutil
import zipfile
from typing import Any, Callable, Dict, List, Optional, Set, Tuple


# =================================================================-----------
# 1. Singly Linked List
# =================================================================-----------

class ListNode:
    """A single node in a SinglyLinkedList."""

    def __init__(self, data: Any) -> None:
        self.data: Any = data
        self.next: Optional[ListNode] = None


class SinglyLinkedList:
    """Custom Singly Linked List with head pointer, insert, delete, and to_list."""

    def __init__(self) -> None:
        self.head: Optional[ListNode] = None
        self._size: int = 0

    def insert(self, data: Any) -> None:
        """Insert a new item at the end of the linked list."""
        new_node = ListNode(data)
        if self.head is None:
            self.head = new_node
        else:
            curr = self.head
            while curr.next is not None:
                curr = curr.next
            curr.next = new_node
        self._size += 1

    def delete(self, target: Any = None, predicate: Optional[Callable[[Any], bool]] = None) -> bool:
        """
        Delete the first node matching `predicate(node.data)` or `node.data == target`.
        Returns True if a node was removed, False otherwise.
        """
        if self.head is None:
            return False

        def matches(item: Any) -> bool:
            if predicate is not None:
                return predicate(item)
            return item == target

        if matches(self.head.data):
            self.head = self.head.next
            self._size -= 1
            return True

        prev = self.head
        curr = self.head.next
        while curr is not None:
            if matches(curr.data):
                prev.next = curr.next
                self._size -= 1
                return True
            prev = curr
            curr = curr.next

        return False

    def find(self, predicate: Callable[[Any], bool]) -> Optional[Any]:
        """Traverse the linked list and return the first item matching predicate."""
        curr = self.head
        while curr is not None:
            if predicate(curr.data):
                return curr.data
            curr = curr.next
        return None

    def to_list(self) -> List[Any]:
        """Traverse from head and return all items as a Python list."""
        result: List[Any] = []
        curr = self.head
        while curr is not None:
            result.append(curr.data)
            curr = curr.next
        return result

    def is_empty(self) -> bool:
        return self.head is None

    def __len__(self) -> int:
        return self._size


# =================================================================-----------
# 2. File System Node & Directed Graph (Adjacency List)
# =================================================================-----------

class Node:
    """
    Vertex in the file system Directed Graph.
    Represents a real 'folder', 'file', or 'shortcut' (symlink / .vlink) on disk.
    Every folder Node stores its immediate children in its own SinglyLinkedList.
    """

    def __init__(
        self,
        node_id: int,
        name: str,
        node_type: str,
        fs_path: str = "",
        size: int = 0,
        target: Optional[Node] = None,
    ) -> None:
        if node_type not in ("folder", "file", "shortcut"):
            raise ValueError(f"Invalid node_type: {node_type}")
        self.id: int = node_id
        self.name: str = name
        self.node_type: str = node_type
        self.fs_path: str = fs_path
        self.size: int = size
        self.target: Optional[Node] = target
        self.children: Optional[SinglyLinkedList] = (
            SinglyLinkedList() if node_type == "folder" else None
        )

    def to_dict(self) -> Dict[str, Any]:
        """Serialize node metadata for API responses."""
        data: Dict[str, Any] = {
            "id": self.id,
            "name": self.name,
            "type": self.node_type,
            "fs_path": self.fs_path,
        }
        if self.node_type == "file":
            data["size"] = self.size
        elif self.node_type == "shortcut" and self.target is not None:
            data["target_id"] = self.target.id
            data["target_name"] = self.target.name
            data["target_fs_path"] = self.target.fs_path
        elif self.node_type == "folder" and self.children is not None:
            data["child_count"] = len(self.children)
        return data


@dataclass
class GraphEdge:
    """Directed edge in the adjacency list."""
    target: Node
    edge_type: str = "contains"  # "contains" | "shortcut"


class DirectedGraph:
    """
    Directed Graph implemented using an Adjacency List.
    Each vertex maps to a SinglyLinkedList of outgoing GraphEdge objects.
    Supports cycle-safe BFS and DFS traversals via a visited set.
    """

    def __init__(self) -> None:
        self.vertices: Dict[int, Node] = {}
        self.adj: Dict[int, SinglyLinkedList] = {}

    def add_vertex(self, node: Node) -> None:
        if node.id not in self.vertices:
            self.vertices[node.id] = node
            self.adj[node.id] = SinglyLinkedList()

    def add_edge(self, src: Node, dst: Node, edge_type: str = "contains") -> None:
        self.add_vertex(src)
        self.add_vertex(dst)
        self.adj[src.id].insert(GraphEdge(target=dst, edge_type=edge_type))

    def remove_edge(self, src: Node, dst: Node, edge_type: Optional[str] = None) -> bool:
        if src.id not in self.adj:
            return False
        return self.adj[src.id].delete(
            predicate=lambda e: e.target.id == dst.id
            and (edge_type is None or e.edge_type == edge_type)
        )

    def remove_vertex(self, node: Node) -> None:
        """Remove a vertex and all incoming/outgoing edges referencing it."""
        if node.id in self.adj:
            del self.adj[node.id]
        if node.id in self.vertices:
            del self.vertices[node.id]
        for edge_list in self.adj.values():
            while edge_list.delete(predicate=lambda e: e.target.id == node.id):
                pass

    def get_neighbors(self, node: Node) -> List[GraphEdge]:
        if node.id not in self.adj:
            return []
        return self.adj[node.id].to_list()

    def bfs(
        self,
        start_node: Node,
        follow_shortcuts: bool = False,
    ) -> List[Tuple[Node, str]]:
        """
        Cycle-safe Breadth-First Search starting from `start_node`.
        Uses a `visited` set of node IDs so shortcut cycles never cause infinite loops.
        Returns a list of (Node, relative_path_string) tuples.
        """
        visited: Set[int] = set()
        queue: List[Tuple[Node, str]] = [(start_node, "/" if start_node.name == "/" else f"/{start_node.name}")]
        visited.add(start_node.id)
        results: List[Tuple[Node, str]] = []

        while queue:
            current, current_path = queue.pop(0)
            results.append((current, current_path))

            for edge in self.get_neighbors(current):
                if edge.edge_type == "shortcut" and not follow_shortcuts:
                    continue
                neighbor = edge.target
                if neighbor.id not in visited:
                    visited.add(neighbor.id)
                    if current_path == "/":
                        next_path = f"/{neighbor.name}"
                    else:
                        next_path = f"{current_path}/{neighbor.name}"
                    queue.append((neighbor, next_path))

        return results

    def dfs(
        self,
        start_node: Node,
        follow_shortcuts: bool = True,
    ) -> List[Node]:
        """
        Cycle-safe Depth-First Search starting from `start_node`.
        Uses a `visited` set of node IDs to prevent infinite loops on cycles.
        """
        visited: Set[int] = set()
        order: List[Node] = []

        def _visit(node: Node) -> None:
            if node.id in visited:
                return
            visited.add(node.id)
            order.append(node)
            for edge in self.get_neighbors(node):
                if edge.edge_type == "shortcut" and not follow_shortcuts:
                    continue
                if edge.target.id not in visited:
                    _visit(edge.target)

        _visit(start_node)
        return order

    def get_shortcut_edges(self) -> List[Dict[str, Any]]:
        """Return all active shortcut edges in the graph for visualization."""
        shortcuts: List[Dict[str, Any]] = []
        for src_id, edge_list in self.adj.items():
            src_node = self.vertices.get(src_id)
            if src_node is None:
                continue
            for edge in edge_list.to_list():
                if edge.edge_type == "shortcut":
                    shortcuts.append({
                        "from_id": src_node.id,
                        "from_name": src_node.name,
                        "to_id": edge.target.id,
                        "to_name": edge.target.name,
                    })
        return shortcuts


# =================================================================-----------
# 3. Navigation Stack
# =================================================================-----------

class StackNode:
    """Internal node for NavigationStack."""

    def __init__(self, folder_node: Node, next_node: Optional[StackNode] = None) -> None:
        self.folder: Node = folder_node
        self.next: Optional[StackNode] = next_node


class NavigationStack:
    """
    Custom Stack tracking the user's current directory path.
    Supports push(), pop(), peek(), and get_path().
    """

    def __init__(self, root_node: Node) -> None:
        self.top: Optional[StackNode] = StackNode(root_node)
        self._size: int = 1

    def push(self, folder_node: Node) -> None:
        """Push a folder Node onto the top of the navigation stack."""
        if folder_node.node_type != "folder":
            raise ValueError("NavigationStack can only push folder nodes.")
        self.top = StackNode(folder_node, self.top)
        self._size += 1

    def pop(self) -> Optional[Node]:
        """
        Pop the top folder from the stack (cd ..).
        Never pops the root directory; returns None if already at root.
        """
        if self._size <= 1 or self.top is None:
            return None
        popped = self.top.folder
        self.top = self.top.next
        self._size -= 1
        return popped

    def peek(self) -> Node:
        """Return the current directory Node at the top of the stack."""
        if self.top is None:
            raise RuntimeError("NavigationStack is empty.")
        return self.top.folder

    def reset_to_root(self) -> None:
        """Pop back until only the root folder remains."""
        while self._size > 1:
            self.pop()

    def to_list(self) -> List[Node]:
        """Return stack frames ordered from bottom (root) to top (current)."""
        frames: List[Node] = []
        curr = self.top
        while curr is not None:
            frames.append(curr.folder)
            curr = curr.next
        frames.reverse()
        return frames

    def get_path(self) -> str:
        """Build the current working directory path (pwd) from the stack."""
        frames = self.to_list()
        if len(frames) <= 1:
            return "/"
        parts = [node.name if node.name != "/" else "(root)" for node in frames[1:]]
        return "/" + "/".join(parts)

    def __len__(self) -> int:
        return self._size


# =================================================================-----------
# 4. Fixed-Size A-Z Lookup Index Array
# =================================================================-----------

class AZLookupIndex:
    """
    Fixed-size 26-slot array ([None] * 26) mapping 'a'-'z' (0-25)
    to a SinglyLinkedList bucket of matching Node references for O(1) bucket lookups.
    """

    def __init__(self) -> None:
        self.buckets: List[Optional[SinglyLinkedList]] = [None] * 26

    @staticmethod
    def _bucket_index(name: str) -> Optional[int]:
        if not name:
            return None
        first_char = name[0].lower()
        if "a" <= first_char <= "z":
            return ord(first_char) - ord("a")
        return None

    def insert(self, node: Node) -> Optional[int]:
        """Insert a Node into its corresponding A-Z linked list bucket."""
        idx = self._bucket_index(node.name)
        if idx is None:
            return None
        if self.buckets[idx] is None:
            self.buckets[idx] = SinglyLinkedList()
        self.buckets[idx].insert(node)
        return idx

    def delete(self, node: Node) -> bool:
        """Remove a Node reference from its A-Z linked list bucket."""
        idx = self._bucket_index(node.name)
        if idx is None or self.buckets[idx] is None:
            return False
        removed = self.buckets[idx].delete(predicate=lambda n: n.id == node.id)
        if self.buckets[idx].is_empty():
            self.buckets[idx] = None
        return removed

    def search(self, query: str) -> Tuple[Optional[int], List[Node]]:
        """
        Perform O(1) bucket lookup by first letter of `query`,
        then scan that bucket's SinglyLinkedList for matching nodes.
        """
        idx = self._bucket_index(query)
        if idx is None or self.buckets[idx] is None:
            return idx, []
        q_lower = query.lower()
        matches: List[Node] = []
        for node in self.buckets[idx].to_list():
            if q_lower in node.name.lower():
                matches.append(node)
        return idx, matches

    def serialize(self) -> List[Dict[str, Any]]:
        """Serialize all 26 A-Z slots for the live UI visualizer."""
        slots: List[Dict[str, Any]] = []
        for i in range(26):
            letter = chr(ord("A") + i)
            bucket = self.buckets[i]
            nodes = (
                [{"id": n.id, "name": n.name, "type": n.node_type} for n in bucket.to_list()]
                if bucket is not None
                else []
            )
            slots.append({
                "index": i,
                "letter": letter,
                "count": len(nodes),
                "nodes": nodes,
            })
        return slots


# =================================================================-----------
# Local Computer File System Coordinator
# =================================================================-----------

class LocalFileSystem:
    """
    Coordinates the DirectedGraph, SinglyLinkedList children,
    NavigationStack, and AZLookupIndex directly on top of a real directory
    on the user's computer.
    """

    VLINK_EXT = ".vlink"

    def __init__(self, root_dir: str, max_nodes: int = 5000) -> None:
        self.max_nodes = max_nodes
        self.truncated = False
        self.mount(root_dir)

    def _create_node(
        self,
        name: str,
        node_type: str,
        fs_path: str = "",
        size: int = 0,
        target: Optional[Node] = None,
    ) -> Node:
        node = Node(
            node_id=self._next_id,
            name=name,
            node_type=node_type,
            fs_path=fs_path,
            size=size,
            target=target,
        )
        self._next_id += 1
        return node

    def mount(self, root_dir: str) -> None:
        """Mount a real directory on disk and index its contents into the data structures."""
        resolved = os.path.abspath(os.path.expanduser(root_dir))
        os.makedirs(resolved, exist_ok=True)
        if not os.path.isdir(resolved):
            raise ValueError(f"Path '{resolved}' is not a valid directory.")
        self.root_dir = resolved
        self.sync_from_disk()

    def sync_from_disk(self) -> None:
        """
        Scan the real mounted directory on disk using cycle-safe traversal
        and rebuild DirectedGraph, SinglyLinkedList children, NavigationStack,
        and AZLookupIndex.
        """
        prev_rel_path = self.stack.get_path() if hasattr(self, "stack") else "/"

        self._next_id = 1
        self.truncated = False
        self.root = self._create_node("/", "folder", fs_path=self.root_dir)
        self.graph = DirectedGraph()
        self.graph.add_vertex(self.root)
        self.index = AZLookupIndex()

        path_to_folder: Dict[str, Node] = {os.path.realpath(self.root_dir): self.root}
        pending_shortcuts: List[Tuple[Node, Node, str]] = []  # (parent, shortcut_node, target_real_path)
        visited_real_dirs: Set[str] = {os.path.realpath(self.root_dir)}

        queue: List[Node] = [self.root]
        while queue:
            if len(self.graph.vertices) >= self.max_nodes:
                self.truncated = True
                break

            parent = queue.pop(0)
            try:
                entries = sorted(os.scandir(parent.fs_path), key=lambda e: (not e.is_dir(follow_symlinks=False), e.name.lower()))
            except OSError:
                continue

            for entry in entries:
                if len(self.graph.vertices) >= self.max_nodes:
                    self.truncated = True
                    break

                entry_path = entry.path
                try:
                    is_symlink = entry.is_symlink()
                except OSError:
                    is_symlink = False

                # 1. OS Symlink or .vlink shortcut file
                if is_symlink or (entry.is_file(follow_symlinks=False) and entry.name.endswith(self.VLINK_EXT)):
                    display_name = entry.name[:-len(self.VLINK_EXT)] if entry.name.endswith(self.VLINK_EXT) else entry.name
                    target_real = self._read_shortcut_target(entry_path, is_symlink)
                    sc_node = self._create_node(display_name, "shortcut", fs_path=entry_path)
                    parent.children.insert(sc_node)
                    self.graph.add_vertex(sc_node)
                    self.graph.add_edge(parent, sc_node, edge_type="contains")
                    self.index.insert(sc_node)
                    if target_real:
                        pending_shortcuts.append((parent, sc_node, target_real))
                    continue

                # 2. Real Folder
                if entry.is_dir(follow_symlinks=False):
                    real_dir = os.path.realpath(entry_path)
                    folder_node = self._create_node(entry.name, "folder", fs_path=entry_path)
                    parent.children.insert(folder_node)
                    self.graph.add_vertex(folder_node)
                    self.graph.add_edge(parent, folder_node, edge_type="contains")
                    self.index.insert(folder_node)
                    path_to_folder[real_dir] = folder_node
                    if real_dir not in visited_real_dirs:
                        visited_real_dirs.add(real_dir)
                        queue.append(folder_node)
                    continue

                # 3. Real File
                if entry.is_file(follow_symlinks=False):
                    try:
                        size = entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        size = 0
                    file_node = self._create_node(entry.name, "file", fs_path=entry_path, size=size)
                    parent.children.insert(file_node)
                    self.graph.add_vertex(file_node)
                    self.graph.add_edge(parent, file_node, edge_type="contains")
                    self.index.insert(file_node)

        # Resolve shortcut edges in DirectedGraph
        for _, sc_node, target_real in pending_shortcuts:
            target_folder = path_to_folder.get(target_real)
            if target_folder is not None:
                sc_node.target = target_folder
                self.graph.add_edge(sc_node, target_folder, edge_type="shortcut")

        # Restore NavigationStack to previous path if still valid
        self.stack = NavigationStack(self.root)
        if prev_rel_path and prev_rel_path != "/":
            for segment in prev_rel_path.strip("/").split("/"):
                if segment == "(root)":
                    continue
                child = self._find_child(self.stack.peek(), segment)
                if child is not None and child.node_type == "folder":
                    self.stack.push(child)
                else:
                    break

    @staticmethod
    def _read_shortcut_target(entry_path: str, is_symlink: bool) -> Optional[str]:
        try:
            if is_symlink:
                return os.path.realpath(entry_path)
            with open(entry_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                target = data.get("target_path")
                return os.path.realpath(target) if target else None
        except (OSError, json.JSONDecodeError, TypeError):
            return None

    @staticmethod
    def _validate_name(name: str) -> str:
        cleaned = (name or "").strip()
        if not cleaned or cleaned in (".", "..", "/") or "/" in cleaned or "\\" in cleaned:
            raise ValueError("Invalid name. Name cannot be empty, '.', '..', '/', or contain '\\'.")
        return cleaned

    def _find_child(self, folder: Node, name: str) -> Optional[Node]:
        if folder.children is None:
            return None
        return folder.children.find(lambda n: n.name == name)

    def mkdir(self, name: str) -> Node:
        cleaned = self._validate_name(name)
        cwd = self.stack.peek()
        if self._find_child(cwd, cleaned) is not None:
            raise ValueError(f"Item '{cleaned}' already exists in '{self.stack.get_path()}'.")

        new_fs_path = os.path.join(cwd.fs_path, cleaned)
        try:
            os.makedirs(new_fs_path, exist_ok=False)
        except FileExistsError:
            raise ValueError(f"Folder '{cleaned}' already exists on disk.")
        except OSError as exc:
            raise ValueError(f"Failed to create folder on disk: {exc}")

        folder = self._create_node(cleaned, "folder", fs_path=new_fs_path)
        cwd.children.insert(folder)
        self.graph.add_vertex(folder)
        self.graph.add_edge(cwd, folder, edge_type="contains")
        self.index.insert(folder)
        return folder

    def touch(self, name: str, content: str = "") -> Node:
        cleaned = self._validate_name(name)
        cwd = self.stack.peek()
        if self._find_child(cwd, cleaned) is not None:
            raise ValueError(f"Item '{cleaned}' already exists in '{self.stack.get_path()}'.")

        new_fs_path = os.path.join(cwd.fs_path, cleaned)
        if os.path.exists(new_fs_path):
            raise ValueError(f"File '{cleaned}' already exists on disk.")

        try:
            with open(new_fs_path, "w", encoding="utf-8") as f:
                f.write(content)
            size = os.path.getsize(new_fs_path)
        except OSError as exc:
            raise ValueError(f"Failed to create file on disk: {exc}")

        file_node = self._create_node(cleaned, "file", fs_path=new_fs_path, size=size)
        cwd.children.insert(file_node)
        self.graph.add_vertex(file_node)
        self.graph.add_edge(cwd, file_node, edge_type="contains")
        self.index.insert(file_node)
        return file_node

    BINARY_EXTS = {
        ".pdf", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico", ".avif",
        ".mp4", ".webm", ".ogv", ".mov", ".m4v", ".avi", ".mkv",
        ".mp3", ".wav", ".ogg", ".m4a", ".flac", ".aac",
        ".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz",
        ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
        ".exe", ".dll", ".so", ".dylib", ".bin", ".pyc", ".class",
        ".ttf", ".otf", ".woff", ".woff2",
    }
    MAX_TEXT_EDIT_BYTES = 2 * 1024 * 1024

    def read_file_content(self, name: str) -> Dict[str, Any]:
        cwd = self.stack.peek()
        target = self._find_child(cwd, name)
        if target is None or target.node_type != "file":
            raise ValueError(f"File '{name}' not found in '{self.stack.get_path()}'.")
        if not os.path.isfile(target.fs_path):
            raise ValueError(f"File '{name}' does not exist on disk.")

        ext = os.path.splitext(target.name)[1].lower()
        try:
            size = os.path.getsize(target.fs_path)
            if ext in self.BINARY_EXTS:
                return {
                    "name": target.name,
                    "fs_path": target.fs_path,
                    "size": size,
                    "ext": ext,
                    "content": "",
                    "is_binary": True,
                }

            truncated = size > self.MAX_TEXT_EDIT_BYTES
            with open(target.fs_path, "rb") as f:
                raw_content = f.read(self.MAX_TEXT_EDIT_BYTES) if truncated else f.read()

            content = ""
            if raw_content.startswith((b"\xff\xfe", b"\xfe\xff")):
                try:
                    content = raw_content.decode("utf-16")
                    is_binary = False
                except UnicodeDecodeError:
                    is_binary = True
            else:
                control_bytes = bytes(
                    [byte for byte in range(32) if byte not in (9, 10, 12, 13)] + [127]
                )
                control_count = len(raw_content) - len(
                    raw_content.translate(None, control_bytes)
                )
                is_binary = (
                    b"\x00" in raw_content
                    or (bool(raw_content) and control_count / len(raw_content) > 0.05)
                )

                if not is_binary:
                    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
                        try:
                            content = raw_content.decode(encoding)
                            break
                        except UnicodeDecodeError:
                            continue
                    else:
                        is_binary = True

            hex_preview = ""
            if is_binary:
                preview_size = 16 * 1024
                preview = raw_content[:preview_size]
                rows = []
                for offset in range(0, len(preview), 16):
                    chunk = preview[offset:offset + 16]
                    hex_bytes = " ".join(f"{byte:02X}" for byte in chunk)
                    ascii_bytes = "".join(
                        chr(byte) if 32 <= byte <= 126 else "." for byte in chunk
                    )
                    rows.append(f"{offset:08X}  {hex_bytes:<47}  |{ascii_bytes}|")
                hex_preview = "\n".join(rows)
                if size > preview_size:
                    hex_preview += f"\n\nPreview truncated: showing {preview_size} of {size} bytes."
                content = ""

            return {
                "name": target.name,
                "fs_path": target.fs_path,
                "size": size,
                "ext": ext,
                "content": content,
                "hex_preview": hex_preview,
                "is_binary": is_binary,
                "truncated": truncated if not is_binary else False,
            }
        except OSError as exc:
            raise ValueError(f"Unable to read file: {exc}")

    def update_file(self, name: str, content: str) -> Node:
        cwd = self.stack.peek()
        target = self._find_child(cwd, name)
        if target is None or target.node_type != "file":
            raise ValueError(f"File '{name}' not found in '{self.stack.get_path()}'.")
        try:
            with open(target.fs_path, "w", encoding="utf-8") as f:
                f.write(content)
            target.size = os.path.getsize(target.fs_path)
        except OSError as exc:
            raise ValueError(f"Failed to write file on disk: {exc}")
        return target

    def ln(self, name: str, target_identifier: Any) -> Node:
        """
        Create a real shortcut on disk (OS symlink if permitted, otherwise .vlink file)
        and add a directed shortcut edge in DirectedGraph.
        """
        cleaned = self._validate_name(name)
        cwd = self.stack.peek()
        if self._find_child(cwd, cleaned) is not None:
            raise ValueError(f"Item '{cleaned}' already exists in '{self.stack.get_path()}'.")

        target_node = self._resolve_folder(target_identifier)
        if target_node is None or target_node.node_type != "folder":
            raise ValueError(f"Target folder '{target_identifier}' not found.")

        link_fs_path = os.path.join(cwd.fs_path, cleaned)
        try:
            os.symlink(target_node.fs_path, link_fs_path, target_is_directory=True)
        except OSError:
            # Windows without Developer Mode/Admin: persist as a .vlink pointer file on disk
            link_fs_path = os.path.join(cwd.fs_path, f"{cleaned}{self.VLINK_EXT}")
            try:
                with open(link_fs_path, "w", encoding="utf-8") as f:
                    json.dump({"target_path": target_node.fs_path}, f, indent=2)
            except OSError as exc:
                raise ValueError(f"Failed to create shortcut on disk: {exc}")

        shortcut = self._create_node(cleaned, "shortcut", fs_path=link_fs_path, target=target_node)
        cwd.children.insert(shortcut)
        self.graph.add_vertex(shortcut)
        self.graph.add_edge(cwd, shortcut, edge_type="contains")
        self.graph.add_edge(shortcut, target_node, edge_type="shortcut")
        self.index.insert(shortcut)
        return shortcut

    def _resolve_folder(self, identifier: Any) -> Optional[Node]:
        if isinstance(identifier, int) or (isinstance(identifier, str) and identifier.isdigit()):
            node_id = int(identifier)
            node = self.graph.vertices.get(node_id)
            if node is not None and node.node_type == "folder":
                return node

        if isinstance(identifier, str):
            for node, path in self.graph.bfs(self.root, follow_shortcuts=False):
                if node.node_type == "folder" and (path == identifier or node.name == identifier or node.fs_path == identifier):
                    return node
        return None

    def cd(self, target: str) -> Node:
        """
        Navigate into a subfolder, follow a shortcut (push to stack),
        go back ('..' pops from stack), or return to root ('/').
        """
        target = (target or "").strip()
        if target == "..":
            popped = self.stack.pop()
            if popped is None:
                raise ValueError("Already at mounted root directory '/'.")
            return self.stack.peek()

        if target == "/":
            self.stack.reset_to_root()
            return self.root

        cwd = self.stack.peek()
        child = self._find_child(cwd, target)
        if child is None:
            raise ValueError(f"'{target}' not found in '{self.stack.get_path()}'.")

        if child.node_type == "folder":
            self.stack.push(child)
            return child

        if child.node_type == "shortcut":
            if child.target is None or child.target.id not in self.graph.vertices:
                raise ValueError(f"Shortcut '{target}' points to a missing folder.")
            self.stack.push(child.target)
            return child.target

        raise ValueError(f"'{target}' is a file, not a folder or shortcut.")

    def find(self, query: str) -> Dict[str, Any]:
        """
        Search using the A-Z lookup array and cycle-safe graph traversal.
        Returns matching nodes with their relative & real disk paths.
        """
        q = (query or "").strip()
        if not q:
            return {"query": "", "bucket": None, "results": []}

        bfs_nodes = self.graph.bfs(self.root, follow_shortcuts=False)
        path_map: Dict[int, str] = {node.id: path for node, path in bfs_nodes}

        bucket_idx, bucket_matches = self.index.search(q)
        if bucket_idx is None:
            q_lower = q.lower()
            matched_nodes = [node for node, _ in bfs_nodes if q_lower in node.name.lower()]
        else:
            matched_nodes = bucket_matches

        results: List[Dict[str, Any]] = []
        for node in matched_nodes:
            if node.id in path_map:
                entry = node.to_dict()
                entry["path"] = path_map[node.id]
                results.append(entry)

        bucket_letter = chr(ord("A") + bucket_idx) if bucket_idx is not None else None
        return {
            "query": q,
            "bucket": bucket_letter,
            "bucket_index": bucket_idx,
            "results": results,
        }

    def rm(self, name: str) -> Dict[str, Any]:
        """
        Delete a real file, folder (and its subtree), or shortcut from disk
        and update SinglyLinkedList, DirectedGraph, and A-Z index.
        """
        cleaned = self._validate_name(name)
        cwd = self.stack.peek()
        target = self._find_child(cwd, cleaned)
        if target is None:
            raise ValueError(f"Item '{cleaned}' not found in '{self.stack.get_path()}'.")

        # Delete from real disk first
        try:
            if target.node_type == "shortcut":
                if os.path.islink(target.fs_path):
                    os.unlink(target.fs_path)
                elif os.path.exists(target.fs_path):
                    os.remove(target.fs_path)
            elif target.node_type == "file":
                if os.path.exists(target.fs_path):
                    os.remove(target.fs_path)
            elif target.node_type == "folder":
                if os.path.exists(target.fs_path):
                    shutil.rmtree(target.fs_path)
        except OSError as exc:
            raise ValueError(f"Failed to delete from disk: {exc}")

        cwd.children.delete(predicate=lambda n: n.id == target.id)
        self.graph.remove_edge(cwd, target, edge_type="contains")

        removed_info = target.to_dict()
        visited_delete: Set[int] = set()
        self._delete_subtree(target, visited_delete)
        return removed_info

    def bulk_rm(self, names: List[str]) -> List[Dict[str, Any]]:
        """Delete multiple items from the current directory."""
        removed: List[Dict[str, Any]] = []
        for name in names:
            removed.append(self.rm(name))
        return removed

    def rename(self, old_name: str, new_name: str) -> Dict[str, Any]:
        """Rename a file, folder, or shortcut on disk and update data structures."""
        old_clean = self._validate_name(old_name)
        new_clean = self._validate_name(new_name)
        if old_clean == new_clean:
            raise ValueError("New name is the same as the current name.")

        cwd = self.stack.peek()
        target = self._find_child(cwd, old_clean)
        if target is None:
            raise ValueError(f"Item '{old_clean}' not found in '{self.stack.get_path()}'.")
        if self._find_child(cwd, new_clean) is not None:
            raise ValueError(f"Item '{new_clean}' already exists in '{self.stack.get_path()}'.")

        is_vlink = target.node_type == "shortcut" and target.fs_path.endswith(self.VLINK_EXT)
        new_fs_name = f"{new_clean}{self.VLINK_EXT}" if is_vlink and not new_clean.endswith(self.VLINK_EXT) else new_clean
        new_fs_path = os.path.join(cwd.fs_path, new_fs_name)

        if os.path.exists(new_fs_path):
            raise ValueError(f"'{new_fs_name}' already exists on disk.")

        try:
            os.rename(target.fs_path, new_fs_path)
        except OSError as exc:
            raise ValueError(f"Failed to rename on disk: {exc}")

        self.sync_from_disk()
        return {"old_name": old_clean, "new_name": new_clean}

    def _copy_or_move(self, name: str, target_identifier: Any, move: bool) -> Dict[str, Any]:
        cleaned = self._validate_name(name)
        cwd = self.stack.peek()
        target_item = self._find_child(cwd, cleaned)
        if target_item is None:
            raise ValueError(f"Item '{cleaned}' not found in '{self.stack.get_path()}'.")

        dest_folder = self._resolve_folder(target_identifier)
        if dest_folder is None or dest_folder.node_type != "folder":
            raise ValueError(f"Destination folder '{target_identifier}' not found.")

        if dest_folder.id == cwd.id:
            raise ValueError("Destination folder is the same as the current folder.")

        if target_item.node_type == "folder":
            src_real = os.path.realpath(target_item.fs_path)
            dst_real = os.path.realpath(dest_folder.fs_path)
            if dst_real == src_real or dst_real.startswith(src_real + os.sep):
                raise ValueError("Cannot copy or move a folder into itself or its subfolder.")

        dest_fs_path = os.path.join(dest_folder.fs_path, os.path.basename(target_item.fs_path))
        if os.path.exists(dest_fs_path):
            raise ValueError(f"'{os.path.basename(target_item.fs_path)}' already exists in destination.")

        try:
            if move:
                shutil.move(target_item.fs_path, dest_fs_path)
            else:
                if target_item.node_type == "folder":
                    shutil.copytree(target_item.fs_path, dest_fs_path, symlinks=True)
                else:
                    shutil.copy2(target_item.fs_path, dest_fs_path, follow_symlinks=False)
        except OSError as exc:
            action = "move" if move else "copy"
            raise ValueError(f"Failed to {action} on disk: {exc}")

        self.sync_from_disk()
        return {"name": cleaned, "destination": dest_folder.fs_path, "action": "move" if move else "copy"}

    def copy(self, name: str, target_identifier: Any) -> Dict[str, Any]:
        """Copy a file, folder, or shortcut to another folder on disk."""
        return self._copy_or_move(name, target_identifier, move=False)

    def move(self, name: str, target_identifier: Any) -> Dict[str, Any]:
        """Move a file, folder, or shortcut to another folder on disk."""
        return self._copy_or_move(name, target_identifier, move=True)

    def zip_items(self, names: List[str], archive_name: str = "") -> Node:
        """Compress one or more items in the current folder into a .zip archive on disk."""
        if not names:
            raise ValueError("Select at least one item to zip.")

        cwd = self.stack.peek()
        targets: List[Node] = []
        for n in names:
            cleaned = self._validate_name(n)
            node = self._find_child(cwd, cleaned)
            if node is None:
                raise ValueError(f"Item '{cleaned}' not found in '{self.stack.get_path()}'.")
            targets.append(node)

        raw_archive = (archive_name or "").strip()
        if not raw_archive:
            base = targets[0].name if len(targets) == 1 else "archive"
            raw_archive = f"{base}.zip"
        clean_archive = self._validate_name(raw_archive)
        if not clean_archive.lower().endswith(".zip"):
            clean_archive += ".zip"

        zip_fs_path = os.path.join(cwd.fs_path, clean_archive)
        if os.path.exists(zip_fs_path):
            raise ValueError(f"Archive '{clean_archive}' already exists.")

        try:
            with zipfile.ZipFile(zip_fs_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for item in targets:
                    if item.node_type == "folder":
                        base_dir = os.path.dirname(item.fs_path)
                        for dirpath, dirnames, filenames in os.walk(item.fs_path, followlinks=False):
                            # Preserve empty folders too
                            if not dirnames and not filenames:
                                rel_dir = os.path.relpath(dirpath, base_dir)
                                zf.write(dirpath, arcname=rel_dir)
                            for fname in filenames:
                                full_path = os.path.join(dirpath, fname)
                                if os.path.islink(full_path):
                                    continue
                                rel_path = os.path.relpath(full_path, base_dir)
                                zf.write(full_path, arcname=rel_path)
                    elif os.path.isfile(item.fs_path):
                        zf.write(item.fs_path, arcname=os.path.basename(item.fs_path))
        except OSError as exc:
            if os.path.exists(zip_fs_path):
                os.remove(zip_fs_path)
            raise ValueError(f"Failed to create zip archive: {exc}")

        self.sync_from_disk()
        created = self._find_child(self.stack.peek(), clean_archive)
        if created is None:
            raise ValueError("Zip created on disk but failed to index.")
        return created

    def unzip_file(self, name: str, dest_folder_name: str = "") -> Dict[str, Any]:
        """Extract a .zip archive in the current folder into a subfolder safely."""
        cleaned = self._validate_name(name)
        cwd = self.stack.peek()
        target = self._find_child(cwd, cleaned)
        if target is None or target.node_type != "file":
            raise ValueError(f"Zip file '{cleaned}' not found.")
        if not zipfile.is_zipfile(target.fs_path):
            raise ValueError(f"'{cleaned}' is not a valid zip archive.")

        folder_name = (dest_folder_name or "").strip()
        if not folder_name:
            folder_name = cleaned[:-4] if cleaned.lower().endswith(".zip") else f"{cleaned}_extracted"
        folder_name = self._validate_name(folder_name)

        dest_dir = os.path.join(cwd.fs_path, folder_name)
        os.makedirs(dest_dir, exist_ok=True)
        dest_real = os.path.realpath(dest_dir)

        try:
            with zipfile.ZipFile(target.fs_path, "r") as zf:
                for member in zf.infolist():
                    member_dest = os.path.realpath(os.path.join(dest_real, member.filename))
                    if os.path.commonpath([dest_real, member_dest]) != dest_real:
                        raise ValueError(f"Unsafe zip entry detected: {member.filename}")
                zf.extractall(dest_real)
        except (OSError, zipfile.BadZipFile) as exc:
            raise ValueError(f"Failed to extract zip archive: {exc}")

        self.sync_from_disk()
        return {"archive": cleaned, "extracted_to": folder_name}

    def get_item(self, name: str) -> Node:
        """Return a child Node in the current directory or raise ValueError."""
        cleaned = self._validate_name(name)
        cwd = self.stack.peek()
        node = self._find_child(cwd, cleaned)
        if node is None:
            raise ValueError(f"Item '{cleaned}' not found in '{self.stack.get_path()}'.")
        return node

    def _delete_subtree(self, node: Node, visited: Set[int]) -> None:
        if node.id in visited:
            return
        visited.add(node.id)

        if node.node_type == "folder" and node.children is not None:
            for child in node.children.to_list():
                self._delete_subtree(child, visited)

            dangling_shortcuts: List[Tuple[Node, Node]] = []
            for v in list(self.graph.vertices.values()):
                if v.node_type == "folder" and v.children is not None:
                    for ch in v.children.to_list():
                        if ch.node_type == "shortcut" and ch.target is not None and ch.target.id == node.id:
                            dangling_shortcuts.append((v, ch))
            for parent_folder, sc in dangling_shortcuts:
                parent_folder.children.delete(predicate=lambda n: n.id == sc.id)
                self.index.delete(sc)
                self.graph.remove_vertex(sc)
                try:
                    if os.path.islink(sc.fs_path):
                        os.unlink(sc.fs_path)
                    elif os.path.exists(sc.fs_path):
                        os.remove(sc.fs_path)
                except OSError:
                    pass

        self.index.delete(node)
        self.graph.remove_vertex(node)

    def get_all_folders(self) -> List[Dict[str, Any]]:
        folders: List[Dict[str, Any]] = []
        for node, path in self.graph.bfs(self.root, follow_shortcuts=False):
            if node.node_type == "folder":
                folders.append({
                    "id": node.id,
                    "name": node.name,
                    "path": path,
                    "fs_path": node.fs_path,
                })
        return folders

    def get_state(self) -> Dict[str, Any]:
        cwd = self.stack.peek()
        items = [child.to_dict() for child in cwd.children.to_list()] if cwd.children else []

        folder_paths = {f["id"]: f["path"] for f in self.get_all_folders()}
        for item in items:
            if item["type"] == "shortcut" and "target_id" in item:
                item["target_path"] = folder_paths.get(item["target_id"], "?")

        stack_frames = [
            {"id": n.id, "name": n.name, "fs_path": n.fs_path}
            for n in self.stack.to_list()
        ]

        return {
            "root_dir": self.root_dir,
            "cwd_fs_path": cwd.fs_path,
            "path": self.stack.get_path(),
            "cwd": cwd.to_dict(),
            "at_root": len(self.stack) <= 1,
            "truncated": self.truncated,
            "items": items,
            "folders": self.get_all_folders(),
            "visualizer": {
                "stack": stack_frames,
                "az_index": self.index.serialize(),
                "shortcuts": [
                    {
                        **sc,
                        "to_path": folder_paths.get(sc["to_id"], sc["to_name"]),
                    }
                    for sc in self.graph.get_shortcut_edges()
                ],
            },
        }


# Backwards-compatible alias
VirtualFileSystem = LocalFileSystem
