"""Claude, with read-only access to your watched projects.

* ``tools``: the only things Claude can do: list projects, search the index,
  list a folder and read a file. All are read-only and limited to watched
  project folders.
* ``chat``: the conversation loop with the Claude API.
"""
