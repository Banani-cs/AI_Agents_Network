import discord
import asyncio
from core.agent import ask_gemini

intents = discord.Intents.default()
intents.message_content = True

client = discord.Client(intents=intents)

@client.event
async def on_ready():
    print(f"We have logged in as {client.user}")

@client.event
async def on_message(message):
    if message.author == client.user:
        return

    if message.content.startswith("Hi"):
        await message.channel.send("Who is he talking to?")
        
    if message.content.startswith("$ask "):
        question = message.content[5:]
        reply = await asyncio.to_thread(ask_gemini, question)
        print("reply:", repr(reply)[:200], "| length:", len(reply) if reply else None)
        await message.channel.send(reply)
