from langgraph.graph import END, START, StateGraph

from ..guardrails.tool_guard import guarded_directory
from . import nodes, workflows
from .state import Turn


def build_graph(doctors, slots):
    """Compile a stateless graph. Django supplies and commits one checkpoint per turn."""
    async def booking(turn):
        return await workflows.book(turn, *guarded_directory(doctors, slots))

    async def existing(turn):
        return await workflows.existing(turn, guarded_directory(doctors, slots)[1])

    builder = StateGraph(Turn)
    builder.add_node("interpret", nodes.interpret)
    builder.add_edge(START, "interpret")
    routes = {"simple": END}
    for name, node in (
        ("booking", booking), ("existing", existing),
        ("clarify", nodes.clarify), ("execute", nodes.execute),
    ):
        builder.add_node(name, node)
        routes[name] = name
        builder.add_edge(name, END)
    builder.add_conditional_edges("interpret", lambda turn: turn["route"], routes)
    return builder.compile()
