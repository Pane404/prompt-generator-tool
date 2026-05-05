from app.features.prompt_generator.template_store import PromptTemplateStore
from app.features.prompt_generator.workflow import PromptWorkflowService
from app.infrastructure.ai.llm_client import LLMClient
from app.infrastructure.sessions.session_store import InMemorySessionStore

prompt_template_store = PromptTemplateStore()
llm_client = LLMClient()
prompt_workflow_service = PromptWorkflowService(prompt_template_store, llm_client)
stream_session_store = InMemorySessionStore()
