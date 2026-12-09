# Unify

## College Match Quiz data

The quiz and university directory can use the U.S. Department of Education's College Scorecard API. Create an API key from the [College Scorecard API documentation](https://collegescorecard.ed.gov/data/api/) and keep it private. Django reads `SCORECARD_API_KEY` from the process environment or the ignored local `.env` file.

Install the dependencies, copy the example to `.env`, enter the key in that file, then start Django in PowerShell:

```powershell
py -m pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env
py manage.py migrate
py manage.py runserver
```

The API response is cached in memory for 12 hours. Scorecard institution data includes enrollment, campus location, tuition/net price, admissions data, and official school website URLs when reported. Quiz and directory results link to each school's website when that URL is available. The quiz accepts optional SAT and ACT scores and compares them with Scorecard's reported school-level average SAT and ACT composite midpoint; this is a fit signal, not an admission prediction, and a school without test-score data is not scored on that factor. When students select mapped majors, the quiz also queries Scorecard's reported four-digit field-of-study programs and caches those results for 12 hours. A reported program match is evidence of related awards, not a guarantee of current availability; a program not found in the records is not treated as proof that the school does not offer it. Campus social life, housing, and transfer acceptance are not reliably scored from Scorecard. Cost and enrollment are reported figures and should be confirmed with each institution.

The quiz also lets students optionally choose one of the 50 U.S. states. That preference limits matches to the selected state; when no state is selected, the shortlist is spread across states when the data allows.

The results page includes optional AI-generated fit insights for the matched colleges. The example configuration uses Google's Gemini Developer API OpenAI-compatible endpoint. Create a Gemini API key in [Google AI Studio](https://aistudio.google.com/apikey), add it as `AI_API_KEY` in the ignored local `.env` file, and restart Django. The `.env.example` file selects Gemini's OpenAI-compatible URL and `gemini-3.8-flash` model; Google's free tier offers free input and output tokens for eligible models, subject to model availability and rate limits. Check Google's [current pricing](https://ai.google.dev/gemini-api/docs/pricing) and [rate limits](https://ai.google.dev/gemini-api/docs/rate-limits).

The Gemini free tier may use submitted content to improve Google's products. Insights send quiz preferences and match details only when a student clicks the insight button; do not send personally identifying student information unless you have the appropriate consent and approval. Keep the key server-side in `.env`, never in browser code. AI insights are limited to five requests per hour per client IP and should be checked against each college's current information. Existing deployments can continue to use `OPENAI_API_KEY` and `OPENAI_MODEL`, or set `AI_API_BASE_URL` and `AI_MODEL` for a compatible provider.

The endpoints are `POST /api/match/` for quiz matches, `POST /api/insights/` for optional AI explanations, and `GET /api/colleges/` for the paginated university directory. The directory accepts `q`, `state`, `setting`, `type`, `max_price`, `program`, `page`, and `page_size` query parameters. Without a Scorecard key, it clearly identifies results as local institution records; school-type filtering requires Scorecard ownership data.

Students can sign up or log in to save colleges from quiz results or the university directory. When a signed-in student completes a quiz, Unify stores the answers and top matches in their private Past Quizzes page. Saved schools are available at `/saved/`, and quiz history is available at `/history/`; these records are scoped to the signed-in account.

Without `SCORECARD_API_KEY`, the quiz uses the local college database and labels results accordingly. If the configured Scorecard API is unavailable, the endpoint reports an error instead of silently switching to local data.