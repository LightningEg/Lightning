"""Is this address a page of this app? A page to go back to arrives in the address or a form, so it is checked first."""


def is_inside(url: str) -> bool:
    """True for a path of this app. "//host" is another site, and a browser reads a backslash as a slash and drops tabs
    and line breaks, so an address path (before its question mark) holding one is refused too."""
    path = url.partition("?")[0]
    return (path.startswith("/") and not path.startswith("//") and "\\" not in path
            and not any(ord(char) < 32 for char in url))
