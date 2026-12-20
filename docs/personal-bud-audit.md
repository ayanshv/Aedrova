# Personal Bud review, December 16

## What the public Dots material supports

I reviewed the text of the [product page](https://chatgpt.com/dots/), [announcement](https://openai.com/index/introducing-dots/), [training hub](https://developers.openai.com/training/dots), [Learn guide](https://learn.chatgpt.com/docs/dots), both walkthroughs and Help Center. The attachment contained text alone. I did not operate a signed-in Dot or inspect the referenced screenshots.

| Area | Evidence | Decision for Aedrova |
| --- | --- | --- |
| Introduction | The [getting started walkthrough](https://developers.openai.com/training/walkthroughs/dots/get-started) links a conversation across devices. | Demonstrate one continuing responsibility, such as checking a competitor's pricing page. Keep setup optional. |
| Identity | The [personalization walkthrough](https://developers.openai.com/training/walkthroughs/dots/personalize) describes a sample phone and a reversible choice of name and image. The handle changes with the name. | Use an immutable UUID for references. Keep editable names out of authorization and history keys. |
| Selection | The [Help Center](https://help.openai.com/en/articles/20001530-getting-started-with-your-dot) describes characters and pets, with edits through the profile. | Display all six silhouettes together. Changing the accent or character leaves selected skills intact. |
| Configuration | The same guide describes app permissions and how previously obtained information can survive disconnection. | Separate preferences from grants. Explain retention before connecting an app. |
| Activity | The guide describes task timelines, requests for input and scheduling controls. | Link reports to the mission and show the next run and pause action alongside the evidence. |
| Visual design | Public text did not establish exact geometry, motion, hover, focus, empty states or breakpoint behavior. | Use labeled keyboard controls and a stationary preview. Verify contrast, screen reader output and narrow windows separately. |

## Existing system and migration boundary

Desktop bud_art.py maps role and name to Navigator, Designer, Marketing, Finance, Research and Product when appearance is automatic. The atlas supports recoloring and blinking. Its clothing and props survive tint changes. That makes specialties recognizable but links appearance to work. The personal collection keeps the six outfits and minimal eyes. A broad trapezoid, cloud, diamond, tilted square, capsule and heart each sit over a small clothed body. Character and accent choices have no effect on routing.

![Personal Bud selection in Qt](images/personal-bud-selector.png)

## Local implementation and limits

1. The public reference audit above covers the accessible documentation. The interactive signed-in Dots flow and screenshot comparisons remain unverified.
2. The database provisions one identity per workspace membership. Only the account can edit it. Account removal from a workspace cascades to its personal history, owned missions and reports. Existing workspace Bud IDs and histories stay in place. Guests get a profile but cannot use private chat or missions. Review retention and guest policy before rollout.
3. My Bud opens the six-character selector. The personal portrait follows the user into chat and the sidebar after opening the profile. Existing workspace connections and legacy conversations retain their art.
4. Selected specialties and individual instructions are included together in the existing private reply path. The user can select one authorized source for the next reply. Tool access still depends on existing grants. Per-skill app policies and automatic import of legacy specialist instructions remain open.
5. First opening My Bud starts six screens. Later visits open private chat. Workspace evidence is opt-in. The integration page lists workspace providers. Connection setup still runs through existing workspace controls.
6. A request like “Watch https://example.com/pricing every 5 minutes” creates a private watch in the DM. Enable Research in My Bud → Skills. Use Missions → More options for manual schedules and delegation. Schedules range from five minutes to a week. The worker checks for due work every five seconds with four concurrent missions per process. Each index returns up to five records. Bud remembers up to 120 recent identifiers and shows partial outages. The worker slows down on failures and skips repeat notifications.
7. A reviewed finding opens the main build form. The user still starts the build. A matching unchanged request returns a coarse private status to Missions. There is no durable correlation for edited requests or restarted clients.
8. Explicitly shared missions and findings appear in the workspace activity view. The directory shows participating Buds. Ask my Bud prepares a draft using the selected finding. Shared mission uniqueness uses workspace, source and normalized query. An owner can offer a shared mission to another active member. The original Bud remains responsible until acceptance. Acceptance transfers the same schedule and change history, invalidates outstanding leases and removes the former owner’s controls. No private chat, grants or private mission transfers. The recipient can decline and the owner can withdraw. There is no automatic reassignment without consent or subscriber management.
9. Local acceptance includes embedded PostgreSQL, Qt offscreen tests, backend fixtures and direct public reads from all three topic sources. Hosted checks use synthetic SQL identities. Separate Google sessions, paid provider calls, mobile rendering and production remain outside this test.

## Staging verification

Staging uses migrations 202612160003_personal_buds.sql and 202612160004_personal_work.sql after desktop notifications. The earlier numbering conflicted with the existing channel-task work. Render staging uses the worker changes on top of 81f4aa3 to retain channel tasks. The service runs the worker beside the web process. While a free instance is asleep no work runs. On wake the worker leases overdue jobs.

The rollback-only staging checks exercised two synthetic members. They verified profile initialization, private chat isolation, duplicate prevention, mission transfer, pause, resume, cancel and notifications. Direct public-source reads returned five records each for Hacker News, GitHub and OpenAlex. Real end-user sign-in and delivery to an operating system notification center need separate verification.

To try a transfer, create a shared mission under My Bud → Missions. Choose the mission and a teammate, then click Delegate. In the recipient account open Missions and select Accept or Decline. After acceptance the first account should see the new owner and lose pause and cancel controls.

## Hosted research acceptance

Render staging ran the cross-source robotics mission twice with a disposable account. The first run retained 15 records, emitted one alert and reported zero failures. The second run on f9d1039 retained the same 15 records and returned “No change.” The alert count stayed at one. The synthetic account and workspace were removed. The staging worker suppresses HTTP client request logs so query strings stay out of those logs.

## Desktop conversation verification

The character determines the outgoing bubble and send color. The separate profile accent remains available for portrait decoration. The client shows Delivered after saving a question and Read when the reply job begins processing it. These states describe software handling. A short opening paragraph can appear separately while remaining part of the same saved reply. Workspace and connector answers wait for evidence checks before display.

The offscreen conversation screenshots use a fixture session and sample dialogue. The typing fixture pauses the worker to test cancellation, late replies, streaming and receipt order. The research screenshots use live responses from GitHub, OpenAlex and Hacker News. A completed source means its search API returned successfully. The linked results have not all been opened or evaluated. Site icons come from github.com/favicon.ico, openalex.org/favicon.png and news.ycombinator.com/favicon.ico. Other sites use a generic indicator. No browsing history is sent to a favicon lookup service.

Run the following from the desktop checkout to repeat the visual checks. This sends the public keyword robotics to the three services.

```sh
BUD_LIVE=1 BUD_SHOTS="$PWD/docs/images/bud-chat" QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q tests/test_personal_chat_ui.py
```

The prompt test intercepts the model boundary. A live provider conversation is still needed to judge tone. For staging acceptance run the command below and choose distinct Google accounts when prompted. This check creates a test workspace and invitation. Verify that only the recipient can accept the shared mission. Check notification delivery on a signed-in device.

```sh
.venv/bin/python scripts/check_staging_bud_privacy.py --config work/staging/public-config.json --report work/staging/personal-bud-check.json
```

## Specialist modes

General, Customer Acquisition, Research, Designer, Engineering, Product and Fundraising share the existing private DM. Pick a specialty in the top left or send a command such as “Switch to Designer mode.” The preference is stored on this device per account, workspace and Bud. A removed or unknown selection falls back to General. Switching leaves drafts, earlier messages, permissions and missions intact. A reply keeps the specialty chosen when the question was sent.

Each specialty provides a work method, a suggested handoff, a model task category, starter prompts and a preferred public source. Provider availability and workspace limits still apply. Select + to add a small UTF-8 text, Markdown or CSV file to a draft. Review handoff opens an editable draft for the existing main agent approval flow.

The new migration 202612160005_personal_modes.sql follows personal_work. It records the specialist on individual messages and stores a versioned method on each mission. Changing a mission invalidates a running lease and preserves the schedule and evidence. Research is required for public checks. Existing missions whose owners lack Research will stop being claimed until the owner enables it. Shared missions require the recipient to have Research before accepting.

The worker ranks matching public records using the selected method and adds a review question or next step. These checks cannot verify private prospects, submit applications or send outreach. Staging verification above predates these changes. Before hosted mode acceptance, deploy the worker and apply the migration in staging, then run the two-account check and inspect a scheduled result after switching the DM to a different specialty.


## Web monitoring on staging · December 17

With Research enabled, send “Track robotics hourly” or “Keep an eye out for weekend events daily” in a private Bud DM. Bud schedules the watch in that conversation. Use public keywords because the search services receive the topic. Use a public HTTPS link without query parameters for a direct page watch. Ask “What are you watching?” to see private watches.

New topic watches search the public web through DuckDuckGo first. If that search returns no usable links, Bud tries Hacker News, GitHub, OpenAlex, DEV and GDELT. For a one-time lookup, send “Search the web for Bay Area accelerators”. The desktop lookup falls back to GitHub, OpenAlex and Hacker News. Bud ranks titles and excerpts using keyword overlap and a local MiniLM encoder. Private watches use Bud instructions and research notes for ranking. Shared watches omit that context. Bud can read up to five initial pages and follow relevant links to two more public domains per check. Some pages decline crawling, redirect or require an account. Check the linked evidence before relying on eligibility or dates.

Staging has the public discovery migration and the staging dispatch script. Supabase checks for due work each minute. A single-use ticket wakes the Render worker when needed. The free service can sleep. One automatic dispatch at 15:50 UTC was accepted at 15:51:03. The first 21 dispatches were all accepted.

Two watches created in a signed-in offscreen desktop session recorded 97 combined checks and nine private alerts by the time of the rollout. The latest checks reached six and seven sources respectively, with four and three unavailable. Signing back in showed the findings. This verifies private inbox delivery. Operating system notification delivery and production uptime remain unverified.

The signed-in monitoring test used revision 619046c. A signed-in tester sent “Track industrial robots every 5 minutes” and received an acknowledgment without a second message. After signing back in, the [DM showed findings from three services](images/bud-chat/staging-watch.png). A separate JavaScript page watch recorded rendered content in 14.5 seconds. The final four watches recorded 101 checks and 11 alerts across the rollout. Cleanup left zero test owners and zero watches for this fixture.

## General web discovery

Revision bb755df adds general search before the specialist fallbacks. A [desktop DM test](images/bud-chat/general-web.png) used a fixture account and live results. It found eight domains for a Bay Area accelerator query. A separate local run of the hosted search code read pages from Slidebean, Accelerator Atlas and Free Startup Funding. The tests did not verify whether any particular application was open.

The worker sends the public topic to the search service. The search results depend on its coverage and availability. Only eligible HTTPS links are considered. The reader skips query strings, private networks and redirects. A direct lookup lists links. Scheduled watches also fetch, rank and compare evidence.

## Signed-in general search and recurring checks, December 17

A disposable staging owner used the local offscreen desktop build with live Supabase authentication. The [signed-in conversation](images/bud-chat/signed-web-watch.png) shows the one-time general search and a privately delivered watch update after signing back in. The last Render worker deployed was 496467d. The staging database includes 202612170002.

Four watches recorded 52 checks and 12 private alerts across revisions from 20:42 to 23:06 UTC. The first two each recorded 25 checks. The app was signed out for over two hours. The original watch started without saved destinations and later acquired nine through hosted discovery. The last run of every watch used saved destinations. When general search is unavailable the worker can reread public pages found during setup or a previous search. This does not guarantee fresh discovery or an exact five-minute interval. Some pages were unavailable.

The revised messages use rules to prioritize a direct program lead and suppress follow-ups containing only roundups. A linked result does not establish an open application. Cleanup confirmed zero test owners and zero associated watches. Production and operating-system notification delivery were outside this test.
