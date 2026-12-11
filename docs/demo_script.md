# Demo script (3 minutes)

One person talks, one person clicks. Type or paste the questions exactly as written; they were all tested. The first four are also in the guide's example questions, so you can click them (use the small arrow to see more).

## Before you start

- Start the API and the page ([README](../README.md#run-it-on-your-laptop)), then open **http://localhost:5500/?scene=tianshang-shengmu-hall-1**. If the tour isn't ready to show, add `&tour=off`.
- Open http://localhost:8000/health and check that it says `"status":"ok"`.
- **Rehearse sparingly on Gemini.** The free tier has a daily limit (20 requests for 3.6 Flash) and allows about 5 per minute. This script uses 6.
- **On a laptop with 16 GB of memory, present with Gemini** (`ANSWER_LLM=gemini`, `AGENT_PRELOAD=false`) and close other programs. With the local model loaded there was no memory left on our laptop and the browser crashed.
- Click away LiveTour's cookie banner, then reload the page just before you begin, so the chat is empty.

## Script

| Time | Do | Say | The audience sees |
| --- | --- | --- | --- |
| **0:00** | Show the page. | "This is a virtual tour of Lungshan Temple with a guide you can ask. It only answers from the temple's brochure and a few public sources, and it always shows which." | The tour fills the screen. The guide is open on the right, with "You are at Tianshang Shengmu Hall 1". Click the round robot button twice to show that it closes and opens the guide. |
| **0:20** | Ask **Who is this goddess?** | "I don't say who I mean. The guide knows which hall I'm standing in." | Tianshang Shengmu, also called Mazu, first; then the other goddesses in the hall. Purple **CAG** badge, source **[B]** (the brochure). |
| **0:45** | Ask **Where is Yue Lao?** Then click **Go to: Guan sheng dijun - Yue lao hall**. | "It gives me the hall, the side of the temple, and takes me there." | "... on the Tiger Gate / Drum Tower (west) side". After the click, the tour itself opens at the Yue Lao Hall (a few seconds), and "You are at" changes too. |
| **1:10** | Ask **I have exams next week, where should I pray?** | "The word 'exam' isn't in our knowledge graph. We map it to learning, and the graph knows which hall is for learning. This is the path it followed." | Wenchang Dijun Hall. Green **GRAPHRAG** badge and the path in words: "Wenchang Dijun Hall is recommended for prayers about learning". |
| **1:35** | Ask **What are the opening hours?** | "Our sources disagree here. A normal chatbot would pick one. Ours shows both, and this step uses no AI model at all." | 06:00-22:00 from the brochure, 06:00-21:30 from Taipei Travel, and the advice to confirm. It appears instantly. |
| **1:55** | Ask **When was Lugang Longshan Temple founded?** | "There are several Longshan temples in Taiwan. It knows this isn't ours." | A polite refusal: "Lugang Longshan Temple is a different temple." |
| **2:10** | Click the **settings** icon at the top of the guide, switch on **Compare**, and ask **Which member of the five Wenchang deities is enshrined in a different hall from Wenchang Dijun, and which hall?** | "The same question to all three methods. CAG has read everything in advance, RAG looks up passages, GraphRAG follows the graph." | Three cards. All three say Guan Sheng Di Jun, in the Guan Sheng Di Jun Hall; only GraphRAG shows its path. |
| **2:40** | Go to the results slide. | "With a strong model all three do well. On a small model running on our laptop they don't: RAG was the most reliable, with 8 of 9 right. So the model matters as much as the method." | The table from [cag_progress.md](cag_progress.md). |

## If something goes wrong

| Problem | Do this |
| --- | --- |
| An answer takes long | Gemini's per-minute limit: the guide says so and waits up to a minute. Go on talking, or ask the opening hours question, which needs no model. |
| "Daily free quota ... is used up" | Show the [screenshots](screenshots/). Opening hours, incense, bell and drum, and Lugang still work live. |
| No internet | The tour and Gemini won't load. Show the screenshots; opening hours, incense, bell and drum, and Lugang still work live. The local model is a fallback only on a computer with more memory; test it beforehand. |
| The page can't reach the guide | Restart the API and reload the page. |

## If someone asks

- **"Can you show the cache?"** Stop the API and close the browser (the local model needs the memory), then run `uv run python -m agent.cli --mode cag "When was the temple founded?" "When was the temple founded?"`. Point out the 9,110 tokens of knowledge, the cache loaded from disk in under a second, and the cache length that is back to 9,110 after each answer.
- **"What if I ask something unclear?"** On a freshly loaded http://localhost:5500 (it starts at **Outside the temple**), ask **What about the other one?** The guide asks back. Answer **The other servant of Mazu, not Qianliyan**, and it finishes the question: Shunfenger.
- **"Does it make things up?"** It is told to answer only from the knowledge, and the strong model said "I don't know" when a fact was missing. The small Qwen model did invent names in our test, which is why we read every answer instead of trusting a score.
- **"Why not only Gemini?"** The cache in the paper has to be on our own machine to build, measure and reset it. Gemini is an optional extra for better wording.
