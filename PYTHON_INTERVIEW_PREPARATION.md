# Python Interview Preparation Guide

**For:** Python interviews, coding rounds, and the CrowdFundPro crowdfunding project  
**Level:** Beginner to intermediate, with selected advanced topics

> Interview questions vary by role and company. This is a practical high-frequency preparation set, not a promise that any company will ask these exact questions.

## How to use this guide

1. Learn a concept in your own words, then explain the example without memorizing it.
2. For coding questions, state assumptions, solve a small example by hand, write the code, and discuss time and space complexity.
3. Use the project examples to connect Python concepts to backend work.
4. The attached *Python notes.pdf* has 19 pages, but each page is an image with no extractable text. OCR was unavailable, so this guide cannot verify or list every topic in that file. Provide a searchable PDF or clear page images for a topic-by-topic match.

## 1. Python fundamentals: interview questions and answers

### What is Python?
Python is a high-level, general-purpose programming language. Its readable syntax and broad ecosystem make it useful for web APIs, automation, data work, and machine learning. Python code is generally compiled to bytecode and executed by an implementation such as CPython; “interpreted” is a useful shorthand, not the whole implementation story.

**Project connection:** The Flask backend uses Python to handle HTTP requests, validate input, query MySQL, and return JSON.

### What does dynamically typed mean?
A variable name can refer to values of different types at different times. Types belong to values, and Python checks operations at runtime.

```python
value = 12
value = "twelve"
```

Dynamic typing makes quick development convenient, but validation still matters. In `routes/campaigns.py`, the goal amount is converted to `float` inside a `try` block before it is used.

### What is the difference between mutable and immutable objects?
Mutable objects can change in place: lists, dictionaries, and sets. Immutable objects cannot: integers, floats, strings, and tuples (though a tuple may contain a mutable object).

```python
items = [1, 2]
items.append(3)  # same list changes
name = "Ada"
name += " Lovelace"  # a new string is created and assigned
```

This matters when passing objects to functions: a function can mutate a passed list. Avoid using a mutable object as a default parameter.

### List vs tuple vs set vs dictionary?
- **List:** ordered, mutable sequence; allows duplicates. Example: a list of donation records.
- **Tuple:** ordered, immutable sequence; useful for a fixed pair such as `(is_suspicious, score)`.
- **Set:** unique values; useful for membership and removing duplicates.
- **Dictionary:** key-value mapping; useful for JSON-like records such as `{"campaign_id": 7}`.

Average membership lookup is typically O(1) for a set or dictionary, while searching a list is O(n). These are average-case expectations, not guarantees for every pathological input.

### `==` vs `is`?
`==` compares values. `is` checks whether two names refer to the same object. Use `is None` to test for `None`; do not use `is` to compare ordinary strings or numbers.

### What is `None`?
`None` is Python's single null-like value, commonly used to mean “no result” or “not set.” For example, a query helper can return `None` when a requested record does not exist.

### What are truthy and falsy values?
Values such as `0`, `0.0`, `""`, `[]`, `{}`, `set()`, and `None` are falsy. Most other objects are truthy. In `data = request.get_json(force=True) or {}`, an absent or empty value falls back to an empty dictionary.

### What do `*args` and `**kwargs` do?
`*args` collects extra positional arguments into a tuple; `**kwargs` collects extra named arguments into a dictionary. The `login_required` decorator accepts `*args, **kwargs` so it can pass through any route function signature.

### What is a shallow copy vs a deep copy?
A shallow copy creates a new outer collection but keeps references to nested objects. A deep copy recursively copies nested objects. Use `copy.copy` and `copy.deepcopy` when needed; avoid copying blindly because it can be expensive and may be incorrect for resources like connections.

### What is a list comprehension?
A compact way to build a list from an iterable, optionally filtering it.

```python
squares = [n * n for n in range(5)]
positive = [n for n in [-2, 0, 4] if n > 0]
```

In `list_campaigns`, a comprehension transforms each database row with `_with_progress` before returning JSON.

### What is a lambda?
A small anonymous function, usually for a short expression, such as `sorted(rows, key=lambda row: row["amount"])`. Use a named `def` when logic is longer or needs a useful name.

### What is the difference between `pass`, `break`, and `continue`?
`pass` does nothing and fills a syntactic block. `break` exits the nearest loop. `continue` skips to the next loop iteration.

### What is a module and a package?
A module is a Python file that can be imported. A package groups modules, typically in a directory. The project imports route modules such as `routes.campaigns` and helper modules such as `db` and `ml_model`.

### What is `if __name__ == "__main__"`?
It runs code only when the file is executed directly, rather than imported. In `app.py`, this condition starts the Flask development server when the module is run as a script.

## 2. Functions, scope, and object-oriented Python

### What is LEGB scope?
Python searches names in this order: Local, Enclosing, Global, Built-in. `global` and `nonlocal` change assignment behavior; use them sparingly because they make state harder to follow.

### Why are mutable default arguments a common bug?
Default expressions are evaluated once when the function is defined, not on every call.

```python
# Bug: calls share the same list
def add_item(item, items=[]):
    items.append(item)
    return items

# Safer
def add_item(item, items=None):
    if items is None:
        items = []
    items.append(item)
    return items
```

### What is a closure?
A function that remembers variables from the scope where it was created. Decorators often use closures to wrap a function while retaining access to it.

### What is a decorator?
A function that takes a function and returns a replacement or wrapper function. The project's `login_required` wrapper checks `session["user_id"]` before calling the protected route. `@wraps(f)` preserves useful metadata such as the original function name.

### Explain class, object, and `self`.
A class defines behavior and data; an object is an instance of that class. `self` refers to the current instance and is passed automatically when an instance method is called.

**Project connection:** `AnomalyDetector` is a class. Its instance stores the model and scaler and provides methods such as `predict` and `_rule_based_check`.

### What are inheritance and polymorphism?
Inheritance lets a class reuse or extend another class. Polymorphism means different objects can respond to the same operation through a shared interface. Prefer composition when it keeps responsibilities clearer; inheritance is not required for every reusable design.

### What are instance, class, and static methods?
- Instance methods receive `self` and work with an object's state.
- Class methods receive `cls` and commonly provide alternate constructors or class-level behavior.
- Static methods receive neither automatically and group a utility with a class conceptually.

### What is a property?
A method exposed with attribute syntax, often used to validate or compute a value. Properties are useful when access should look simple but needs logic.

### What are dunder methods?
Special methods such as `__init__`, `__repr__`, and `__len__` that let objects work with Python syntax and built-ins.

## 3. Errors, files, iterators, and advanced basics

### How do `try`, `except`, `else`, and `finally` work?
`try` contains code that may fail; `except` handles selected exceptions; `else` runs if no exception occurred; `finally` runs whether or not an exception occurred, often for cleanup. Catch the specific exception you expect. The campaign endpoint catches `TypeError` and `ValueError` for invalid numeric input.

### `raise` vs `return`?
`return` gives a normal result to the caller. `raise` signals an error and unwinds the current call unless handled. Use exceptions for exceptional conditions and structured return values for normal alternatives.

### What is a context manager?
An object used with `with` to reliably set up and clean up a resource. A file opened with `with open(...)` closes even when an error occurs. In `db.py`, `with conn.cursor() as cur` manages the cursor, and `finally: conn.close()` closes the connection.

### Iterable, iterator, and generator?
An iterable can produce an iterator (for example, a list). An iterator returns one item at a time with `next`. A generator is a convenient iterator created with `yield` or a generator expression; it can avoid storing all results at once.

```python
def campaign_ids(rows):
    for row in rows:
        yield row["id"]
```

### What is a generator expression?
Like a list comprehension, but lazy: `(n * n for n in range(1_000_000))`. Use it when values can be consumed one at a time; materialize a list when you need repeated indexing or iteration.

### What is a type hint?
A readable annotation describing expected types. Python does not generally enforce hints at runtime by itself; tools such as type checkers can use them.

```python
def percent(current: float, goal: float) -> float:
    return 100.0 * current / goal if goal > 0 else 0.0
```

### What is a `dataclass`?
A decorator that generates common methods for classes primarily holding data, such as an initializer and representation. A dictionary can still be more appropriate for flexible JSON records.

### What is the GIL?
In standard CPython builds, the Global Interpreter Lock historically allows only one thread at a time to execute Python bytecode within a process. Threads are often useful for I/O-bound work; multiprocessing can use multiple CPU cores for CPU-bound Python work, with extra process and data-transfer overhead. Python versions and build configurations can differ, so be precise about the implementation.

### Thread vs process vs async?
Threads share memory and suit tasks waiting on network/disk I/O. Processes have separate memory and can run CPU work in parallel, with higher communication cost. `asyncio` uses cooperative concurrency for many tasks that yield while waiting; it requires async-compatible code. Flask endpoints in this project are synchronous.

### How do you handle JSON and HTTP errors in this project?
The API reads JSON, validates values, and returns JSON plus an HTTP status. For example, invalid donation amounts return a 400 response; missing campaigns return 404; `login_required` returns 401 when the session has no user.

## 4. Python in this project: topics to explain in an interview

Use the codebase to answer “Tell me about a Python project you built.” A concise version:

> “I built a Flask JSON API for a crowdfunding app. Blueprints separate authentication, campaigns, donations, admin, and notifications. A MySQL helper centralizes queries. Routes validate input and use session-based decorators for access control. Donations are checked by an anomaly detector, stored in MySQL, and optionally recorded on Ethereum. The React frontend calls the API.”

Be ready to explain the flow in `routes/donations.py`:

1. Read and validate the amount.
2. Load the campaign and check status and goal.
3. Count recent donations and call the anomaly detector.
4. Insert the donation and update the campaign total.
5. Attempt a blockchain write and save a returned transaction hash.
6. Return a JSON response with the donation and campaign status.

**Design discussion to prepare:** a DB transaction should protect the donation insert and campaign total update so a failure cannot leave them inconsistent. The current helper commits each `commit=True` query separately; describe how you would extend it to group dependent changes atomically. Also discuss what should happen if the chain is unavailable after the database donation is saved, and how retries or a background job could make the process more robust.

## 5. Expected Python coding-round questions

For each, learn the pattern and test empty input, duplicates, and boundary values.

### Reverse a string

```python
def reverse_string(text: str) -> str:
    return text[::-1]

print(reverse_string("crowd"))  # d w o r c without spaces: "dworc"
```

Time O(n), extra space O(n) for the resulting string. In an interview, clarify whether slicing is allowed.

### Check whether a string is a palindrome

```python
def is_palindrome(text: str) -> bool:
    normalized = "".join(ch.casefold() for ch in text if ch.isalnum())
    return normalized == normalized[::-1]
```

For example, `"A man, a plan, a canal: Panama"` returns `True`. Time and space O(n).

### Count character frequency

```python
from collections import Counter

def char_counts(text: str) -> dict[str, int]:
    return dict(Counter(text))
```

`char_counts("donate")` returns counts for each character. Time O(n); the result takes O(k) space for k distinct characters.

### Find the first non-repeating character

```python
from collections import Counter

def first_unique(text: str) -> str | None:
    counts = Counter(text)
    return next((ch for ch in text if counts[ch] == 1), None)
```

`first_unique("swiss")` returns `"w"`. Time O(n), space O(k).

### Check whether two strings are anagrams

```python
from collections import Counter

def are_anagrams(a: str, b: str) -> bool:
    return Counter(a.replace(" ", "").casefold()) == Counter(b.replace(" ", "").casefold())
```

`are_anagrams("listen", "silent")` is `True`. State how punctuation and spaces should be handled.

### Remove duplicates while preserving order

```python
def unique_in_order(values):
    seen = set()
    result = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result
```

`unique_in_order([4, 2, 4, 1, 2])` gives `[4, 2, 1]`. Average time O(n), space O(n). This version assumes values are hashable.

### Find the second-largest distinct number

```python
def second_largest(values):
    distinct = sorted(set(values))
    return distinct[-2] if len(distinct) >= 2 else None
```

`second_largest([8, 3, 8, 5])` gives `5`. Time O(n log n). Ask whether “second largest” means distinct; a one-pass O(n) variant is possible.

### Two Sum: return indices of a pair adding to target

```python
def two_sum(nums: list[int], target: int) -> tuple[int, int] | None:
    seen = {}
    for i, value in enumerate(nums):
        needed = target - value
        if needed in seen:
            return seen[needed], i
        seen[value] = i
    return None
```

`two_sum([2, 7, 11, 15], 9)` returns `(0, 1)`. Average time O(n), space O(n). Checking before inserting also handles using two copies of the same number at different indices.

### Merge two sorted lists

```python
def merge_sorted(a, b):
    i = j = 0
    merged = []
    while i < len(a) and j < len(b):
        if a[i] <= b[j]:
            merged.append(a[i]); i += 1
        else:
            merged.append(b[j]); j += 1
    return merged + a[i:] + b[j:]
```

Time O(n + m), extra space O(n + m). Common follow-up: merge in place if one input has spare capacity.

### Binary search in a sorted list

```python
def binary_search(values, target):
    left, right = 0, len(values) - 1
    while left <= right:
        mid = (left + right) // 2
        if values[mid] == target:
            return mid
        if values[mid] < target:
            left = mid + 1
        else:
            right = mid - 1
    return -1
```

Time O(log n), space O(1). The input must already be sorted.

### Balanced brackets

```python
def balanced(text: str) -> bool:
    pairs = {")": "(", "]": "[", "}": "{"}
    stack = []
    for ch in text:
        if ch in "([{":
            stack.append(ch)
        elif ch in pairs:
            if not stack or stack.pop() != pairs[ch]:
                return False
    return not stack
```

Time O(n), space O(n). The stack remembers opening brackets until their matching close appears.

### Factorial and Fibonacci

```python
def factorial(n: int) -> int:
    if n < 0:
        raise ValueError("n must be non-negative")
    result = 1
    for value in range(2, n + 1):
        result *= value
    return result


def fibonacci(n: int) -> int:
    if n < 0:
        raise ValueError("n must be non-negative")
    a, b = 0, 1
    for _ in range(n):
        a, b = b, a + b
    return a
```

Both are iterative O(n) time and O(1) extra space. This `fibonacci(n)` returns the nth Fibonacci number using F(0)=0, F(1)=1.

### Flatten a one-level nested list

```python
def flatten_once(nested):
    return [item for group in nested for item in group]

print(flatten_once([[1, 2], [3], []]))  # [1, 2, 3]
```

For arbitrary nesting, recursion or an explicit stack is needed; clarify whether strings count as iterable groups.

### Word frequency

```python
from collections import Counter
import re

def word_counts(text: str) -> dict[str, int]:
    words = re.findall(r"[a-zA-Z0-9']+", text.casefold())
    return dict(Counter(words))
```

Time O(n) in the text length, with space based on unique words.

### Find missing number from 0 through n

```python
def missing_number(nums: list[int]) -> int:
    n = len(nums)
    return n * (n + 1) // 2 - sum(nums)
```

Assumes exactly one distinct value from `0..n` is missing and there are no other errors. Time O(n), extra space O(1).

### Validate a donation amount

```python
def parse_positive_amount(raw) -> float:
    try:
        amount = float(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError("amount must be numeric") from exc
    if amount <= 0:
        raise ValueError("amount must be positive")
    return amount
```

This demonstrates conversion and targeted exception handling like the donation endpoint. For real money, prefer decimal arithmetic (`decimal.Decimal`) rather than binary floating point, and validate limits and currency explicitly.

### Write a simple decorator

```python
from functools import wraps

def announce(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        print("Calling", func.__name__)
        return func(*args, **kwargs)
    return wrapper
```

The project’s login decorator follows this structure but checks session state and can return an HTTP response before calling the route.

### Read a text file safely

```python
def read_lines(path):
    with open(path, encoding="utf-8") as file:
        return [line.rstrip("\n") for line in file]
```

The `with` statement closes the file automatically. Add handling for `OSError` if the caller needs a friendly error.

## 6. Final section: expected Python DSA questions

For every DSA question: explain a simple example, state the data structure, give complexity, and mention assumptions. The final project note under each question connects the idea to this crowdfunding codebase.

In an interview, narrate the reasoning before typing. For example: “I will use a dictionary because I need fast lookup of values I have already seen. I will scan once, so the expected time is linear, and the dictionary can store up to n values.” Then walk through a small input and check edge cases.

### 1. Two Sum (hash map)
**Question:** Find two indices whose values add to a target.  
**Simple explanation:** For `[2, 7, 11]` and target `9`, when we see `2`, remember its index. At `7`, the missing partner is `9 - 7 = 2`, so return those indices.  
**Complexity:** Average O(n) time, O(n) space.

```python
def two_sum(nums, target):
    earlier_index = {}
    for index, value in enumerate(nums):
        partner = target - value
        if partner in earlier_index:
            return earlier_index[partner], index
        earlier_index[value] = index
    return None
```

**Dry run:** With `[2, 7, 11]` and target `9`, first store `{2: 0}`. At `7`, the partner is `2`, already stored, so return `(0, 1)`. Each value is looked up once, which avoids checking every pair.

**Project example:** In `routes/donations.py`, a dictionary could track donation totals grouped by donor ID while processing rows; looking up a donor's existing total is the same fast key lookup idea as remembering a Two Sum complement.

### 2. Valid parentheses (stack)
**Question:** Check if bracket pairs are correctly nested.  
**Simple explanation:** Push each opening bracket. When a closing bracket appears, it must match the latest opening bracket. A stack is last-in, first-out.  
**Complexity:** O(n) time and O(n) space.

```python
def valid_parentheses(text):
    matching_open = {")": "(", "]": "[", "}": "{"}
    stack = []
    for char in text:
        if char in "([{":
            stack.append(char)
        elif char in matching_open:
            if not stack or stack.pop() != matching_open[char]:
                return False
    return len(stack) == 0
```

**Dry run:** For `"([])"`, push `(`, push `[`, match and remove `[`, then match and remove `(`. The stack is empty at the end, so it is valid. An unexpected closing bracket fails immediately; leftover opening brackets fail at the end.

**Project example:** The database helper uses nested `with` blocks and a `try/finally` cleanup pattern. A stack is not used there, but the last-in-first-out idea helps explain how nested resources should be closed in reverse order.

### 3. Binary search (sorted array)
**Question:** Find an element in a sorted array.  
**Simple explanation:** Check the middle. If the target is smaller, discard the right half; if larger, discard the left half. Repeat.  
**Complexity:** O(log n) time and O(1) space iteratively.

```python
def binary_search(values, target):
    left, right = 0, len(values) - 1
    while left <= right:
        middle = (left + right) // 2
        if values[middle] == target:
            return middle
        if values[middle] < target:
            left = middle + 1
        else:
            right = middle - 1
    return -1
```

**Dry run:** In `[2, 5, 8, 12, 16]`, search for `12`. The middle value is `8`; because `12` is larger, discard the left half. The new middle is `12`, so return its index. Each comparison cuts the remaining search range roughly in half.

**Project example:** `list_campaigns` asks MySQL to `ORDER BY created_at DESC`; if you later retrieve a sorted in-memory list and need to locate a specific timestamp boundary, binary search can narrow the candidate range. The current endpoint itself uses SQL filtering, not Python binary search.

### 4. Merge intervals (sorting)
**Question:** Combine overlapping intervals.  
**Simple explanation:** Sort by start time. Keep the current interval; if the next starts before it ends, extend the end. Otherwise save it and begin a new interval.  
**Complexity:** O(n log n) time due to sorting; O(n) output space.

```python
def merge_intervals(intervals):
    if not intervals:
        return []
    intervals = sorted(intervals)
    merged = [list(intervals[0])]
    for start, end in intervals[1:]:
        if start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return merged
```

**Dry run:** `[[1, 3], [2, 4], [7, 8]]` sorts in the same order. `[2, 4]` overlaps `[1, 3]`, so extend it to `[1, 4]`. `[7, 8]` does not overlap, so keep it separately. Output: `[[1, 4], [7, 8]]`.

**Project example:** Donation timestamps in `routes/donations.py` can be grouped into time windows for reporting. If those windows overlap, merging intervals gives one continuous activity period per donor.

### 5. Sliding window: longest substring without repeats
**Question:** Find the longest substring with all unique characters.  
**Simple explanation:** Move a right pointer across the string. When a repeated character enters the window, move the left pointer past its previous position. Store last-seen positions in a dictionary.  
**Complexity:** O(n) time, O(k) space.

```python
def longest_unique_substring(text):
    last_seen = {}
    left = 0
    best = 0
    for right, char in enumerate(text):
        if char in last_seen and last_seen[char] >= left:
            left = last_seen[char] + 1
        last_seen[char] = right
        best = max(best, right - left + 1)
    return best
```

**Dry run:** For `"abba"`, the window grows to `"ab"`. The second `b` repeats inside the window, so move the left edge past the previous `b`. This avoids incorrectly keeping the earlier `a` in the window. The longest unique substring has length `2`.

**Project example:** The donation route counts donations in the last hour. A sliding window is a related pattern for calculating rolling activity across an ordered event stream; the current project asks MySQL for the count rather than implementing this window in Python.

### 6. Top K frequent elements (hash map + heap)
**Question:** Return the k most frequent values.  
**Simple explanation:** Count each value, then keep the largest k counts with a min-heap.  
**Complexity:** O(n log k) after counting, with O(n) count storage.

```python
from collections import Counter
import heapq

def top_k_frequent(values, k):
    counts = Counter(values)
    return heapq.nlargest(k, counts, key=counts.get)
```

**Dry run:** For `[1, 1, 1, 2, 2, 3]`, counts are `{1: 3, 2: 2, 3: 1}`. With `k=2`, return `1` and `2`. Clarify how ties should be handled if the question requires a specific ordering.

**Project example:** An admin report could find the campaigns with the most donations by counting `campaign_id` values or, more efficiently for large data, by using SQL `GROUP BY` and `ORDER BY`. The frequency-counting idea is the same.

### 7. Reverse a linked list
**Question:** Reverse `1 -> 2 -> 3` to `3 -> 2 -> 1`.  
**Simple explanation:** Walk through nodes while keeping three references: previous, current, and next. Reverse each pointer as you go.  
**Complexity:** O(n) time and O(1) extra space.

```python
class Node:
    def __init__(self, value, next_node=None):
        self.value = value
        self.next = next_node

def reverse_list(head):
    previous = None
    current = head
    while current is not None:
        next_node = current.next  # save the rest before changing the link
        current.next = previous
        previous = current
        current = next_node
    return previous
```

**Dry run:** For `1 -> 2 -> 3`, first save node `2`, point node `1` backward to `None`, then advance. Repeat for `2` and `3`. The returned head is node `3`. Saving `next_node` first prevents losing access to the unprocessed nodes.

**Project example:** The project represents donation history as database rows, not linked-list nodes. If events were represented as linked nodes in memory, pointer reversal would reorder that chain; in this app SQL ordering is handled with `ORDER BY donated_at DESC`.

### 8. Detect a linked-list cycle (fast and slow pointers)
**Question:** Determine whether following `next` pointers eventually loops.  
**Simple explanation:** Move one pointer by one step and another by two. If they meet, there is a cycle; if the fast pointer reaches the end, there is none.  
**Complexity:** O(n) time and O(1) space.

```python
def has_cycle(head):
    slow = fast = head
    while fast is not None and fast.next is not None:
        slow = slow.next
        fast = fast.next.next
        if slow is fast:
            return True
    return False
```

**Dry run:** If nodes point `A -> B -> C -> B`, the slow pointer moves one edge and the fast pointer moves two. Because the path loops, the fast pointer eventually catches the slow pointer. If there is no loop, `fast` reaches `None`.

**Project example:** This repository does not model campaigns or donations as linked lists, but the technique is useful when reviewing any future in-memory chain of related records; it detects a loop without storing every visited node.

### 9. BFS / shortest path in an unweighted graph
**Question:** Find the fewest edges between two nodes.  
**Simple explanation:** Start from the source and visit all neighbors, then neighbors of those nodes. A queue preserves this breadth-first order.  
**Complexity:** O(V + E) time and O(V) space.

```python
from collections import deque

def shortest_distance(graph, start, target):
    queue = deque([(start, 0)])
    visited = {start}
    while queue:
        node, distance = queue.popleft()
        if node == target:
            return distance
        for neighbor in graph.get(node, []):
            if neighbor not in visited:
                visited.add(neighbor)
                queue.append((neighbor, distance + 1))
    return None
```

**Dry run:** If `A` connects to `B` and `C`, BFS visits both at distance 1 before exploring their neighbors at distance 2. Therefore, the first time it reaches the target is along a path with the fewest edges. This assumes every edge has equal cost.

**Project example:** If you model user-to-campaign relationships as a graph for recommendations, BFS can find campaigns reachable through a small number of donor connections. The existing project uses relational tables, not a graph traversal.

### 10. DFS / connected components
**Question:** Visit all reachable nodes or count separate groups.  
**Simple explanation:** Follow one path deeply using recursion or a stack, then backtrack.  
**Complexity:** O(V + E) time, O(V) space.

```python
def reachable_nodes(graph, start):
    visited = set()
    stack = [start]
    while stack:
        node = stack.pop()
        if node in visited:
            continue
        visited.add(node)
        stack.extend(graph.get(node, []))
    return visited
```

**Dry run:** Starting at `A`, DFS follows one neighbor as far as it can, recording each visited node. If it reaches a node already seen, it skips it, which prevents an infinite loop in cyclic graphs. The set returned is the component reachable from `A`.

**Project example:** A future fraud investigation tool could represent related accounts and donations as a graph, then use DFS to inspect all records connected to a suspicious account. Current anomaly detection uses numeric features and Isolation Forest, not DFS.

### 11. Dynamic programming: climbing stairs
**Question:** If you can climb one or two steps, how many ways reach step n?  
**Simple explanation:** Ways to reach step n equals ways to reach n-1 plus ways to reach n-2. Keep the last two answers instead of recomputing them.  
**Complexity:** O(n) time and O(1) space.

```python
def climbing_ways(n):
    if n < 0:
        return 0
    one_step_before = 1  # ways to reach step 0
    two_steps_before = 0
    for _ in range(n):
        current = one_step_before + two_steps_before
        two_steps_before = one_step_before
        one_step_before = current
    return one_step_before
```

**Dry run:** For 3 steps, the counts are 1 way to reach step 1, 2 ways to reach step 2, and 3 ways to reach step 3. Each answer reuses the two earlier answers instead of exploring all paths repeatedly.

**Project example:** There is no staircase calculation in the current crowdfunding flow. The same “reuse smaller answers” technique could support a future Python report that repeatedly calculates cumulative totals for increasing time periods.

### 12. Sorting and Big-O
**Question:** Compare common sorting algorithms and explain complexity.  
**Simple explanation:** Python's `sorted()` and `.sort()` use Timsort, which is stable and performs well on partially ordered real-world data. Sorting n items is O(n log n) in average and worst-case asymptotic complexity. `sorted()` returns a new list; `.sort()` modifies the list in place.  
**Complexity:** O(n log n) typical and worst-case time; sorting may use O(n) extra memory.

**Project example:** The campaign endpoint requests `ORDER BY c.created_at DESC` from MySQL. If rows were already loaded and needed Python-side ordering, use `sorted(rows, key=lambda row: row["created_at"], reverse=True)` and explain that it creates a new list.

## 7. Quick complexity reference

| Operation / pattern | Typical time | Typical extra space |
|---|---:|---:|
| List membership | O(n) | O(1) |
| Set/dict membership | O(1) average | O(n) to store n items |
| Linear search | O(n) | O(1) |
| Binary search | O(log n) | O(1) iterative |
| Sorting | O(n log n) | often O(n) |
| BFS / DFS | O(V + E) | O(V) |
| Two Sum hash map | O(n) average | O(n) |

## 8. Last-minute interview checklist

- Explain mutability, identity, equality, scope, and default arguments.
- Use list, tuple, set, and dictionary for the right reason.
- Explain decorators, generators, context managers, and exceptions with a project example.
- Practice strings, hash maps, two pointers, stacks, binary search, sorting, BFS/DFS, and basic dynamic programming.
- State assumptions and cover empty input, duplicates, invalid input, and boundary values.
- State time and space complexity in plain language.
- Explain the donation request from validation through DB and optional blockchain integration.
- Be honest about project tradeoffs: SQL commits, numeric money representation, synchronous chain call, and failure/retry behavior.

## 9. Git, GitHub, Postman, and VS Code interview preparation

These tools often come up in a project discussion. Be ready to explain what you used each one for and describe one real workflow from this repository.

### Git and GitHub

#### What is Git, and how is it different from GitHub?
Git is a version control system that records changes to files and lets developers work with project history and branches. GitHub is an online service for hosting Git repositories and collaborating through pull requests, issues, and code review. Git can be used without GitHub.

#### What are a repository, commit, and branch?
- A **repository** contains project files and their version history.
- A **commit** is a saved snapshot with a message describing the change.
- A **branch** is a separate line of work. Developers can build a feature on a branch without changing the main branch until it is reviewed and merged.

#### What is the difference between `git add` and `git commit`?
`git add` puts selected changes in the staging area. `git commit` saves the staged changes as a new entry in the local repository history.

```bash
git status
git add backend/routes/campaigns.py
git commit -m "Validate campaign goal amount"
```

#### What is the difference between `git fetch` and `git pull`?
`git fetch` downloads remote updates but does not integrate them into the current branch. `git pull` fetches and then integrates them, usually by merge or rebase depending on configuration and options.

#### What do `git push` and `git pull` do?
`git push` sends local commits to a remote repository. `git pull` brings remote changes into the current local branch. Before pushing, I check `git status` and make sure I am on the intended branch.

#### What is a merge conflict, and how do you resolve it?
A conflict occurs when Git cannot automatically combine edits to the same part of a file. I inspect the conflict markers, decide what the final code should be, remove the markers, run the relevant checks, then stage and commit the resolved file. I do not blindly accept one side without understanding the change.

#### What is `.gitignore`?
It lists files and directories Git should normally leave untracked, such as virtual environments, caches, build output, and local secrets. It does not remove a file that Git already tracks; that requires untracking it separately. Never commit passwords, API keys, or private environment files.

#### What is a pull request?
A pull request proposes merging changes from one branch into another on a hosting service such as GitHub. It gives teammates a place to review the diff, discuss changes, and run checks before merging.

#### A simple Git workflow to describe
“I create or switch to a feature branch, make a small change, inspect it with `git status` and a diff, stage and commit it with a clear message, push the branch, and open a pull request for review.”

### Postman and API testing

#### What is Postman used for?
Postman is a client for sending HTTP requests to an API and inspecting the response. I can set the method and URL, add headers or authentication, send JSON in the body, and check the status code and response data without using the frontend.

#### Explain GET, POST, PUT, PATCH, and DELETE.
- **GET** retrieves data.
- **POST** submits data, often to create a resource or trigger an operation.
- **PUT** usually replaces a resource as a whole.
- **PATCH** updates part of a resource.
- **DELETE** requests removal of a resource.

The API's actual behavior depends on its contract; I check the route documentation or implementation rather than assuming every server follows the same convention.

#### What is the difference between headers and the request body?
Headers carry request metadata, such as `Content-Type: application/json` or an authorization token. The body carries the submitted content, for example a JSON campaign title and goal amount. A GET request commonly has no body.

#### What do common HTTP status codes mean?
- **200 OK:** request succeeded.
- **201 Created:** a resource was created.
- **400 Bad Request:** input is invalid.
- **401 Unauthorized:** authentication is missing or invalid.
- **403 Forbidden:** the user is authenticated but lacks permission.
- **404 Not Found:** the resource or route was not found.
- **500 Internal Server Error:** an unexpected server-side failure occurred.

Use the status code together with the response body to understand the result; do not treat every response as success just because Postman received one.

#### How would you test a protected endpoint in Postman?
I would first authenticate using the API's login flow, then send the protected request with the session cookie or token the API expects. I would also test the unauthenticated case and confirm it returns the expected 401 or 403 response. This project uses session-based authentication, so preserving the login cookie matters.

#### How would you test validation in an API?
Send a valid request first, then try boundary and invalid cases: missing required fields, wrong types, empty strings, negative or zero amounts where invalid, unknown IDs, and unauthenticated access. Check both the status code and the returned JSON. For a donation endpoint, I would verify that an invalid amount is rejected and does not create a donation record.

### VS Code

#### What is VS Code, and what do you use it for?
VS Code is a code editor with features commonly used for development, including syntax highlighting, search, source control integration, an integrated terminal, extensions, and debugging. I use it to navigate the project, edit code, run commands in the terminal, and inspect changes.

#### How do you run and debug a Python project in VS Code?
I select the project's Python interpreter or virtual environment, open the integrated terminal, install or activate the project's dependencies as instructed, and run the app with its documented command. To debug, I set a breakpoint, start the debugger with the correct launch configuration, and inspect variables and the call stack as the code runs.

#### What is a VS Code extension?
An extension adds editor capabilities, such as Python language support, formatting, linting, or Git integration. I install only extensions that help the project and keep the project's setup instructions as the source of truth for required tools.

#### How do you format and find code in VS Code?
I use the editor's format command with the formatter configured for the project, and use workspace search to find a route, function, or setting across files. I review the resulting diff so formatting or search-driven edits do not introduce unrelated changes.

### Practice questions connecting the tools to this project

1. **How would you test the campaign creation API?** In Postman, send a POST request with JSON and the required authentication. Check the success status and returned campaign, then try missing and invalid fields and verify they are rejected.
2. **How would you contribute a fix?** In VS Code, locate the route and make the change; inspect the diff, commit it on a Git branch, push it to GitHub, and open a pull request.
3. **What would you do if the API returns 401?** Check whether the endpoint requires login, whether the login request succeeded, and whether Postman is sending the session cookie or expected token.
4. **How do you avoid committing local configuration?** Keep secrets in local environment configuration, ensure that file is ignored and not already tracked, and commit a safe example configuration without real credentials when the project needs one.

### Short preparation plan

- **Day 1:** Practice `status`, `add`, `commit`, `branch`, `switch`, `pull`, `push`, and explaining a merge conflict.
- **Day 2:** Use Postman to test one public endpoint and one protected endpoint with success, invalid input, and unauthorized cases.
- **Day 3:** In VS Code, practice selecting the Python environment, finding a route, setting a breakpoint, and explaining the request flow.
- **Before the interview:** Explain one end-to-end change in this project: where you edited it, how you tested the API, and how you would commit and submit it for review.
