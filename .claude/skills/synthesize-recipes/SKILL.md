---
name: synthesize-recipes
description: Turn queued TikTok transcripts + descriptions in pending/ into original, structured recipes written to the Obsidian vault. Use when the user asks to process, synthesize, or extract queued TikTok recipes, or runs /synthesize-recipes.
---

# Synthesize Recipes

Process every queued job in `pending/` into a finished recipe markdown file in the Obsidian vault, then move each processed job to `done/`.

## Steps

1. List every `*.json` file in `pending/`. If there are none, say so and stop.
2. For each job file, in any order:
   a. Read the JSON. It has `video_id`, `source_url`, `creator`, `description`, `transcript`, `created_at`.
   b. **Clean the inputs before extracting anything.** Both `description` and `transcript` are noisy real-world text:
      - `description` mixes real recipe content with hashtags (`#fyp`, `#foodtiktok`, ...), emojis, calls-to-action ("follow for more", "link in bio", "comment your favorite"), and captions unrelated to the recipe. Discard all of that; keep only sentences/fragments that name ingredients, quantities, steps, or preparation tips.
      - `transcript` mixes recipe narration with filler speech ("um", "so guys"), tangents, and sponsor/brand mentions. Discard all of that; keep only the parts that describe what's being made or how.
      - If, after cleaning, there isn't enough content in either field to identify a real recipe, skip this job (leave its file in `pending/`), print a one-line warning naming the `video_id`, and move on to the next job.
   c. From the cleaned content, synthesize an **original, transformed** recipe (in your own words — not a copy of the transcript or description) as this structure:
      - `name`: short recipe title
      - `description`: one or two sentence summary
      - `recipeIngredient`: list of ingredient strings, each with quantity where known (e.g. "2 cups flour")
      - `recipeInstructions`: ordered list of step strings, rewritten as clear, original instructions
      - `recipeYield`: servings, if inferable, else omit
      - `prepTime` / `cookTime` / `totalTime`: ISO 8601 durations (e.g. "PT15M"), only if inferable from the content; omit fields you can't reasonably infer rather than guessing
   d. Render the structure as markdown:

      ```markdown
      # {name}

      **Source:** [{creator} on TikTok]({source_url})

      {description}

      ## Ingredients

      - {ingredient 1}
      - {ingredient 2}

      ## Steps

      1. {step 1}
      2. {step 2}

      ## Notes

      {1-3 sentences, in your own words, with any useful tips drawn from the transcript/description — e.g. substitutions mentioned, texture cues, timing warnings}

      ---
      *Extracted and adapted from a TikTok video by {creator}. [Original video]({source_url})*
      ```

      Omit the `## Notes` section entirely if there's nothing genuinely useful to add beyond the ingredients/steps.
   e. Derive a filename slug from `name` (lowercase, spaces to hyphens, strip punctuation), and write the markdown to `<vault>/recipes/<slug>.md`. If a file with that slug already exists, append `-<video_id>` to disambiguate rather than overwriting.
   f. Move the job file from `pending/<video_id>.json` to `done/<video_id>.json`.
   g. From `backend/`, inside its venv, run `python -m app.status mark_synthesized <video_id> recipes/<slug>.md` (use the exact relative path written in step e, relative to the vault root) — this marks the job synthesized in the status registry and refreshes the `FoodTok Recipe Log.md` table in the vault with a link to the recipe.
3. After processing every job, report a short summary: how many recipes were written, and which (if any) were skipped and why.

## Notes for this skill

- Never reproduce the TikTok description or transcript verbatim in the output — the point is a transformed, original recipe with attribution, not a copy.
- Always include the source link and creator attribution; never omit it.
- `pending/`, `done/`, and the vault's `recipes/` folder paths come from the backend's configured directories (see `backend/.env`). Ask the user for these paths if they aren't obvious from the project.
- Step g's `mark_synthesized` command must be run from `backend/` with its venv active (same as any other backend command) — it imports `app.status`, which isn't on the path otherwise.
