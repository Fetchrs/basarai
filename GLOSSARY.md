# Basar

Basar lets a person keep their brands in one place and generate on-brand marketing images for them, using their own image-provider accounts.

## Language

### Brands

**Brand**:
A business identity that one **User** owns; everything else in Basar belongs to a Brand.
_Avoid_: Project, workspace, account

**Brand Kit**:
The answers that describe how a **Brand** looks and sounds (tagline, tone, audience, colors, words to avoid), and the summary derived from them.
_Avoid_: Brand profile, style guide, brand settings

**Logo**:
The single image a **Brand** uses as its mark.

**Provider Key**:
A **Brand**'s own API key for an image **Provider**, kept secret by Basar and never shown back.
_Avoid_: API key (ambiguous), credential, token

**Provider**:
An outside image-generation service a **Brand** brings its own account for (OpenAI or Gemini).
_Avoid_: Model, vendor, engine

### Images

**Generation**:
One request to produce a single image for a **Brand** from a prompt, plus its outcome. "Make an image" and "generate an image" both mean creating a Generation.
_Avoid_: Render, creation, job, image (for the record itself)

**Platform Preset**:
A named target placement (such as an Instagram post or a YouTube thumbnail) that fixes a **Generation**'s size and shape.
_Avoid_: Size, format, template

**Logo Mode**:
How a **Generation** uses the **Brand**'s **Logo**: not at all, described in the prompt, stamped on as a watermark, or both.

### People and agents

**User**:
A person signed in to Basar who owns **Brands**.
_Avoid_: Customer, account, member

**Agent**:
An AI assistant (such as Claude or Codex) that a **User** connects to Basar so it can act on their **Brands** for them.
_Avoid_: Bot, integration, client
