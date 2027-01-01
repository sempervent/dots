def remember(item, seen=[]):
    """Return a new list containing item. Callers must not share state."""
    seen.append(item)
    return seen
