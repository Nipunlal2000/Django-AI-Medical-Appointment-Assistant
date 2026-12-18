from uuid import uuid4

from google.cloud import dialogflow_v2 as dialogflow

from .. import config
from .base import NLUProvider, result


class DialogflowProvider(NLUProvider):
    """One opaque ES session per CLI conversation."""

    def __init__(self):
        self.session_id = uuid4().hex

    async def detect_intent(self, text, *, timezone, today):
        project = config.DIALOGFLOW_PROJECT_ID
        if not project or len(text) > 256:
            return result("dialogflow", status="unavailable")
        try:
            client_class = dialogflow.SessionsAsyncClient
            if config.GOOGLE_APPLICATION_CREDENTIALS:
                client = client_class.from_service_account_file(config.GOOGLE_APPLICATION_CREDENTIALS)
            else:
                client = client_class()  # Application Default Credentials
            async with client:
                request = dialogflow.DetectIntentRequest(
                    session=client.session_path(project, self.session_id),
                    query_params=dialogflow.QueryParameters(time_zone=timezone),
                    query_input=dialogflow.QueryInput(
                        text=dialogflow.TextInput(text=text, language_code="en")
                    ),
                )
                response = await client.detect_intent(
                    request=request, timeout=config.AI_REQUEST_TIMEOUT, retry=None
                )
            query = response.query_result
            if not query.intent or query.intent.is_fallback:
                return result("dialogflow")
            return result(
                "dialogflow", query.intent.display_name, dict(query.parameters),
                query.intent_detection_confidence,
            )
        except Exception:
            # SDK exceptions may include credentials, project details or query text.
            return result("dialogflow", status="error")
