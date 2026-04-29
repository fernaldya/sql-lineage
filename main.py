from app import app, _load

if __name__ == "__main__":
    _load()
    app.run(debug=True, port=5050)
