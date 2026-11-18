# BrouCode
A browser workspace for prototyping an interface or reviewing an AI change to an existing repository.

| Choose | Provide | What opens |
|---|---|---|
| Code chat | A question, optional source excerpt and optional skill | A conversation with a local open checkpoint. Browser inference needs WebGPU. |
| Skills | Choose one of eight workflows | Inspect instructions, view upstream sources or start a session with the selected skill |
| Starter preview | A name or brief and a community-feed or storefront pattern | A clickable HTML starter with sample content, source and download |
| Repository trial | A local Git repository, a ticket and an external Python unittest suite | Model activity, approval prompts, check results and a verified patch when successful |
| Recent sessions | A recorded run | Actual checks, model usage when available and the resulting patch |

## Open the local platform
From the open-code-agent folder, run `python broucode.py` (Windows: `py -3 broucode.py`). The browser opens automatically. Python 3.11+ and Git are required. For a live trial also start the local model on port 11434 and the supported isolated test runner described in README.md.

## How a repository trial works
```mermaid
flowchart TD
 A["Describe the change"] --> B["Copy the repository and run the acceptance suite"]
 B --> C["Model proposes a patch"]
 C --> D{"Approve the diff?"}
 D -->|No| E["Stop"]
 D -->|Yes| F["Run isolated checks"]
 F -->|Failure, budget remains| C
 F -->|Pass| G["Download verified patch"]
```

The hosted studio can build template-based starters directly in the browser and inspect recorded results. Session history is stored in that browser. Likes and cart counts last for the current preview. Starter patterns use a deterministic template. Repository trials use the existing local open-model engine. The model can fail to solve the ticket; open Checks to see the evidence. A successful run offers its patch as a download. The initial workspace contains a verified replay and an unsuccessful real Qwen trial.
