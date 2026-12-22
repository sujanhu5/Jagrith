from fastapi import FastAPI

app = FastAPI()


@app.get("/report")
def report():
    return {"orders": 0}
