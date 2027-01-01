def lookup_user(cursor, name):
    cursor.execute(f"SELECT id FROM users WHERE name = '{name}'")
