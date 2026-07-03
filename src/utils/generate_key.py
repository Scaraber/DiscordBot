import secrets

api_key = secrets.token_urlsafe(32)  # ~43-character key
print(api_key)
