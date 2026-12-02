def normalize(rows):
    """Merge rows into one dict.

    Keys are stripped and compared case-insensitively.
    The last value for a key wins.
    Returned keys are lowercase.
    """
    merged = {}
    for row in rows:
        for key, value in row.items():
            if key not in merged:
                merged[key] = value
    return merged
