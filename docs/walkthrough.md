# Connecting Claude to a Local FLUX Image Generator

This is a walkthrough of the full experience — from adding the connector to Claude generating an image on your machine.

---

## Step 1: Add the custom connector in Claude.ai

Go to **Settings → Connectors → Add custom connector**, enter your public tunnel URL, and hit Add.

![Add custom connector](f1.png)

---

## Step 2: Authorize

Claude.ai opens the `/login` page served by your local MCP server. Enter your `MCP_SECRET` and click Authorize.

![Authorization page](f3.png)

---

## Step 3: Connected

Claude.ai confirms the connection. The `generate_image` tool shows up under **Tool permissions**.

![Connected to Fluxy](f4.png)

---

## Step 4: Ask Claude to make an image

Prompt Claude with anything. Here: *"make an image. Something funny.. you choose!"*

Claude loads the tool, calls `generate_image`, and the request hits your local server.

![Claude calling generate_image](f5.png)

---

## Step 5: The server does its thing

Your Mac pulls the FLUX Klein 4B weights from HuggingFace (first run only, ~8GB), loads the model, and runs inference.

![Server terminal output](f6.png)

---

## Step 6: Result

Claude returns the generated image inline. In this case: **"World's Okayest Manager. Deeply unimpressed by Q2."**

![Result in Claude.ai](f7.png)

---

## The generated image

![Cat manager](output.png)

---

## Works on mobile too

The same connector works in the Claude iOS/Android app.

![Claude mobile](claude-phone.jpg)
