from dotenv import load_dotenv
import anthropic

load_dotenv()  # loads ANTHROPIC_API_KEY from the .env file
client = anthropic.Anthropic()  # the client finds the key automatically

response = client.messages.create(
    model="claude-opus-5-5",
    max_tokens=2000,
    messages=[{
        "role": "user",
        "content": "In three sentences, explain what an equity analyst at a hedge fund does day to day.",
    }],
)

# The answer can contain several blocks (for example the model's thinking); print only the text
print("".join(block.text for block in response.content if block.type == "text"))
print("Tokens used:", response.usage.input_tokens, "in,", response.usage.output_tokens, "out")