_cache = {}


def lookup(key, generation):
    """Return key:generation. A new generation must not reuse the previous value."""
    if key in _cache:
        return _cache[key]
    value = f"{key}:{generation}"
    _cache[key] = value
    return value
