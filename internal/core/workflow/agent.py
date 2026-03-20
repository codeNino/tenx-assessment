from langchain_core.language_models import BaseLanguageModel
from langchain.agents import create_agent
from langchain.agents.structured_output import ProviderStrategy
from langchain.agents.middleware import ToolCallLimitMiddleware

from .dto import AgentResponse, ToolContext
from .tools import search_knowledge_base, PythonREPLTool
from .prompt import SYSTEM_PROMPT


def get_tenx_agent(llm: BaseLanguageModel):
    tool_call_limiter = ToolCallLimitMiddleware(run_limit=3)
    return create_agent(
            llm,
            tools=[search_knowledge_base, PythonREPLTool()],
            context_schema=ToolContext,
            system_prompt=SYSTEM_PROMPT,
            response_format=ProviderStrategy(AgentResponse),
            middleware=[tool_call_limiter]
        )