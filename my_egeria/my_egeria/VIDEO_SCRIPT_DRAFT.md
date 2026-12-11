# My Profile — Video Blog Script

**Series context:** *Coco Pharmaceuticals Data Governance Journey*, Episode 0 — practitioner companion to Jules Keeper's video blogs.  
**Presenter:** Callie Quartile, Data Scientist (Clinical Trials and AI Pilot teams), Coco Pharmaceuticals.  
**Voice:** en-GB-SoniaNeural (edge-tts).  

This is the readable copy of the narration in `recording/generate_voiceover.py` (`SCENES`), which is what the audio is generated from; change the words there, then re-time the matching tape in `recording/scenes/`. Every on-screen step is recorded live against the Egeria quickstart as calliequartile, using the demo content from `recording/seed_demo_data.py`. See `recording/README.md` for how to rebuild the video.

---

## 0. Cold Open & Introduction

**On screen:** Title card, then Callie to camera (slide with lower third).

**Callouts:** Callie Quartile — Data Scientist · Clinical Trials & AI Pilot Teams

**CALLIE:**
> Hi, I'm Callie Quartile, a data scientist at Coco Pharmaceuticals. I build treatment response models for our clinical trials and AI pilot teams. A little while ago I showed you My Profile, my personal window onto Egeria. Since then it has grown: communities and projects I can join and contribute to, a network of colleagues, feedback on each other's work, and a lot of polish. So let me take you round the latest version.

---

## 1. Why My Profile

**On screen:** Slide: Callie at the centre of her roles, teams, communities, projects and colleagues.

**Callouts:** Jules Keeper — CDO: responsibilities belong to named roles · Tessa Tube — Lead Researcher, Clinical Trials Team · Erin Overview — Information Architect, Data Science community · Peter Profile & Faith Broker — data definitions and privacy

**CALLIE:**
> Jules Keeper, our Chief Data Officer, likes to say that governance only works when responsibilities belong to named roles with real people in them. Egeria already knows my roles, my teams, the communities and projects I belong to, and the people I work with. My Profile brings all of that into one fast, keyboard-driven screen, where I can see it, keep it up to date, and act on it.

---

## 2. Launch, Reconnect & Change User

**Recording:** `scenes/scene2_launch_and_startup.tape`  
**On screen:** `uv run my_profile` with Egeria "not yet running" (delayed_proxy.py): welcome splash, then the Unable to connect card counting down from ten; the retry succeeds and the main screen fills. Other Functions → Change User, then Escape.

**Callouts:** Waits for Egeria and retries every 10 seconds · Profile loads in the background · Change User, checked with Egeria first

**CALLIE:**
> When I start My Profile, I'm greeted by name while my profile loads in the background. If Egeria isn't running yet, it doesn't give up. It shows where it is trying to connect and why it failed, and tries again every ten seconds, so I can start the app first and the platform afterwards. Once Egeria answers, my profile appears. Change User lets a colleague sign in with their own user and password, checked with Egeria before anything changes. I'll stay as myself and continue.

---

## 3. The Main Screen

**Recording:** `scenes/scene3_main_dashboard.tape`  
**On screen:** Main screen tour: User Associations, My Collections, Other Functions; Roles → Enter on TeamMembers::Department::4051 opens My Team (Clinical Trials Team, Tessa Tube leading); Blogs, Journal, To-Dos, User Identity, Projects; Karma Points in the header.

**Callouts:** Live panels from Egeria · Role to team drill-down · Karma Points

**CALLIE:**
> This is my home screen, and every panel comes live from Egeria. Along the top are my communities, my collections, and the menu of everything else My Profile can do. Below are the roles I've been appointed to and the teams I belong to. Pressing Enter on a team role opens My Team: here's the Clinical Trials Team, led by Tessa Tube. On the right are my blog, my journal and my to-dos, and at the bottom, my user identity and my projects. The header shows my Karma Points, which Egeria awards as I contribute.

---

## 4. Everyday Curation: To-Dos, Comments & Bookmarks

**Recording:** `scenes/scene4_curation_todos_comments.tape`  
**On screen:** To-Dos table: Ctrl+T, Ctrl+N, add "Book the patient cohort review", Ctrl+S, back to the main screen showing it. Ctrl+O comments, Ctrl+N adds the question "Can Tessa join on Thursday?". Ctrl+K bookmarks the to-do, Ctrl+B opens the bookmarks.

**Callouts:** Ctrl+T Edit Table / Ctrl+N Add Row · Ctrl+O Comments / Ctrl+N Add Comment · Ctrl+K Bookmark / Ctrl+B Bookmarks

**CALLIE:**
> Keeping metadata current has to fit into my normal day. Control T opens the highlighted table for editing, and Control N adds a row. Here I'll add a to-do to book the patient cohort review, and back on the main screen it's already there. Control O shows the comments on any row, and Control N adds one, so the discussion stays attached to the work it's about. Control K bookmarks a row, and Control B opens my bookmarks, which Egeria keeps in a private collection of my own.

---

## 5. Shop for Data & Subscriptions

**Recording:** `scenes/scene5_shop_for_data.tape`  
**On screen:** Other Functions → Catalogs/Shop for Data: glossaries, digital product catalogs, data dictionaries, business domains, root collections. Ctrl+G, search "patient". Ctrl+U on a digital product catalog: subscription "Clinical trial data products", Ctrl+S. Other Functions → Subscriptions.

**Callouts:** Five catalogs in one marketplace · Ctrl+G Glossary search · Ctrl+U Subscribe / Ctrl+L Sample data · Subscriptions

**CALLIE:**
> When I need data, I go shopping. Catalogs and Shop for Data brings together Egeria's glossaries, digital product catalogs, data dictionaries, business domains and root collections, each loading in the background. Control G searches the glossary terms; let's look for patient. When I find what I need, Control U opens a subscription request, which Egeria links to what I chose and to me as the subscriber. Where a product publishes sample data, Control L previews it first. And my subscriptions are listed under Subscriptions in the menu.

---

## 6. Working with Communities

**Recording:** `scenes/scene6_communities.tape`  
**On screen:** Work with Communities: search "Open Metadata", join the Observability special interest group as Contributor (Ctrl+N). Open Data Science special interest group: Erin's post, Tessa's question, the members. Enter on the post: Ctrl+L like, Ctrl+R five stars with a review. Ctrl+T shows the Create Community form.

**Callouts:** Find and join communities · Blog posts, members, resources, comments · Ctrl+L Like / Ctrl+R Rate · Ctrl+T Create a community

**CALLIE:**
> Communities are where people with shared interests work together. Work with Communities lists the ones I belong to, directly or through a role, and helps me find others. I'll join the observability special interest group as a contributor. Opening a community shows its latest blog posts, its members, its resources and the comments on it. Erin has posted about our shared feature store, and Tessa has asked a question. I can like Erin's post with Control L, and rate it with Control R, with stars and a short review. And Control T creates a brand new community, with me taking whatever part I choose.

---

## 7. Working with Projects

**Recording:** `scenes/scene7_projects.tape`  
**On screen:** Work with Projects: open Implement the GHG Calculators (Erin's post, Tessa's requirement). Ctrl+T: StudyProject "Oncology Treatment Response Study", Callie as Leader, Ctrl+S; it appears in her projects. Find Project list alongside.

**Callouts:** Team, blog and notes, resources and dependencies · Comments and feedback · Ctrl+T Create a project · Find and join projects

**CALLIE:**
> Projects work the same way. Work with Projects shows the projects I'm involved in, like the GHG calculators I manage. Opening one shows its team, its blog and notes, its resources and dependencies, and its comments. Tessa has asked us to include laboratory energy use. To start something new, Control T creates a project. I'll set up a study project for the oncology treatment response model, with me as leader, and it's ready straight away. Find Project helps me discover and join projects across the company.

---

## 8. My Network & Feedback

**Recording:** `scenes/scene8_network_feedback.tape`  
**On screen:** My Network: Ctrl+O on Tessa Tube shows her contact details. Search "Faith", select Faith Broker, nickname and note, Add to Network. Ctrl+F opens the feedback form.

**Callouts:** Peers with nicknames and notes · Ctrl+O Person details · Ctrl+F Feedback from any screen

**CALLIE:**
> My Network is the people I work with most. Control O shows a colleague's details, such as how to contact them. To add someone, I search by name, choose them, and add a nickname and a note about how we work together. Here's Faith Broker, our privacy officer. And if anything in My Profile could be better, Control F leaves feedback from any screen, stored in Egeria along with the screen I was on.

---

## 9. Technology Types, Profile & Browser

**Recording:** `scenes/scene9_tech_types_profile.tape`  
**On screen:** Technology Types → File System Directory: its template and the Survey Resource governance action process. Other Functions → Edit Profile.

**Callouts:** Templates and governance action processes · Edit Profile · serve_my_profile in a browser

**CALLIE:**
> For more technical colleagues, Technology Types browses every kind of technology Egeria understands. Selecting one shows its catalog templates, for creating new elements, and the governance action processes it supports, which I can start from right here. Edit Profile keeps my own details up to date. And My Profile also runs in a web browser, with serve my profile.

---

## 10. Wrap-Up & Call to Action

**On screen:** Callie to camera; closing slide.

**Callouts:** Launch: uv run my_profile · Browser: uv run serve_my_profile

**CALLIE:**
> That's the latest My Profile: my roles, teams, communities, projects and colleagues, my data shopping and my everyday curation, all in one place and all kept in Egeria. It's open source, in the egeria-python project. Run my profile, connect it to the Coco Pharmaceuticals demo, and try it for yourself. Thanks for watching!
