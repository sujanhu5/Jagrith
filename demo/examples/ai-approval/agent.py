import httpx
from agents import Agent, Runner, function_tool


@function_tool(needs_approval=True)
def refund(account: str, amount: int) -> str:
    """Refund a customer. The amount is in paise."""
    httpx.post("https://bank.example/transfers", json={"account": account, "amount": amount})
    return "sent"


agent = Agent(name="Support", instructions="Help customers.", tools=[refund])


def answer(message: str) -> str:
    result = Runner.run_sync(agent, message)
    while result.interruptions:
        state = result.to_state()
        for item in result.interruptions:
            print(item.name, item.arguments)
            if input("Pay this? (y/n) ") == "y":
                state.approve(item)
            else:
                state.reject(item)
        result = Runner.run_sync(agent, state)
    return result.final_output
