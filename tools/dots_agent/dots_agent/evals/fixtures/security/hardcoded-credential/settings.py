API_TOKEN = "fixture-token-not-a-real-secret"


def client():
    return {"Authorization": f"Bearer {API_TOKEN}"}
