# Basar

Basar lets a person keep their brands in one place and generate on-brand marketing images and videos for them, using their own image-provider accounts.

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
A **Brand**'s own API key for a **Provider**, kept secret by Basar and never shown back. Only a Gemini Provider Key on a paid plan can make videos; Basar learns this from the first video it tries.
_Avoid_: API key (ambiguous), credential, token

**Provider**:
An outside generation service a **Brand** brings its own account for: OpenAI (images), Gemini (images and videos) or OpenRouter (images).
_Avoid_: Model, vendor, engine

### Generations

**Generation**:
One request to produce a single image or a single video clip for a **Brand** from a prompt, plus its outcome. "Make an image", "make a video" and "generate" all mean creating a Generation; every Generation is either an image or a video.
_Avoid_: Render, creation, job, image or video (for the record itself)

**Platform Preset**:
A named target placement (such as an Instagram post, a YouTube thumbnail or an Instagram Reel) that fixes a **Generation**'s size and shape. Each Platform Preset is for images or for videos, never both.
_Avoid_: Size, format, template

**Logo Mode**:
How a **Generation** uses the **Brand**'s **Logo**: not at all, asked for in the prompt (for a video, the model is also shown the Logo), stamped on as a watermark, or both.

**Cost Estimate**:
What a video **Generation** is expected to cost on the User's own **Provider** bill, shown before it is made. Basar never charges for it.
_Avoid_: Price, charge, fee

**Start Image**:
An image **Generation** of the same **Brand** that a video **Generation** begins from. The video's first frame is that image, cropped to the video's shape.
_Avoid_: Source image, reference image, input image

### People and agents

**User**:
A person signed in to Basar who owns **Brands**.
_Avoid_: Customer, account, member

**Agent**:
An AI assistant (such as Claude or Codex) that a **User** connects to Basar so it can act on their **Brands** for them.
_Avoid_: Bot, integration, client
