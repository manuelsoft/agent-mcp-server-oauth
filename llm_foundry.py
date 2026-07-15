import os
from azure.ai.inference import ChatCompletionsClient
from azure.core.credentials import AzureKeyCredential

def chat_complete(messages):
    endpoint = os.environ["FOUNDRY_ENDPOINT"]
    key = os.environ["FOUNDRY_API_KEY"]
    model = os.environ["FOUNDRY_MODEL"]

    client = ChatCompletionsClient(
        endpoint=endpoint,
        credential=AzureKeyCredential(key)
    )
    
    response = client.complete(
        model=model,
        messages=messages,
        temperature=0.2,
        max_tokens=800,
    )

    return response.choices[0].message.content