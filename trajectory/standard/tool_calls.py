"""How many tool calls the agent made in a thread. A trajectory evaluator: it reads each message of the thread."""


def evaluate(ctx):
    messages = ctx.trajectory["messages"]
    return {"tool_calls": float(sum(1 for message in messages if message.get("role") == "tool"))}
