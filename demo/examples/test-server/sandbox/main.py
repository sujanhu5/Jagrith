from fastapi import FastAPI

app = FastAPI()


@app.post("/pay")
def pay(body: dict):
    return {"status": "pretended", **body}
