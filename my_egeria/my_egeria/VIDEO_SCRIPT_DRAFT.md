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
> Hi, I'm Callie Quartile, a data scientist at Coco Pharmaceuticals. I build treatment response models for our clinical trials and AI pilot teams. You may have seen My Profile before: it's my personal window onto Egeria. It has come a long way since then. I can now run a project from start to finish, work with my teams, and see how it all fits together, and every screen opens in a moment. So let me take you round the latest version.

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

## 3. The Main Screen & Getting Around

**Recording:** `scenes/scene3_main_dashboard.tape`  
**On screen:** Main screen tour: User Associations, My Collections, Other Functions, Roles, Teams, Blogs, Journal, To-Dos, User Identity, Projects. Back to Roles with Shift+Tab; Enter on TeamMembers::Department::4051 opens the Clinical Trials Team, Ctrl+L its hierarchy, Escape back to the team, Q home; Karma Points in the header.

**Callouts:** Live panels from Egeria · Tab and arrows to move, Enter to open · Escape goes back, Q goes home · Keys for each screen along the bottom · Karma Points

**CALLIE:**
> This is my home screen, and every panel comes live from Egeria. Along the top are my communities, my collections, and the menu of everything else My Profile can do. Below are my roles and my teams, then my blog, my journal and my to-dos, and at the bottom, my user identity and my projects. Getting around is simple. Tab moves from panel to panel, and the arrow keys move within one. Enter opens whatever is highlighted: a community, a team, a project, or the team behind one of my roles. Escape takes me back a step, and Q brings me straight home from almost anywhere. The keys I can use are always listed along the bottom, and the header shows my Karma Points, which Egeria awards as I contribute.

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
**On screen:** Other Functions → Catalogs/Shop for Data: glossaries, digital product catalogs, data dictionaries, business domains, root collections. Enter on Digital Products derived from Open Metadata, then on Actor, Places and Product Master Data; List of Locations shows its details and the first rows of its data. Ctrl+U: subscription "Trial site locations", Ctrl+S. Escape to the shop; Ctrl+G, search "hospital". Other Functions → Subscriptions.

**Callouts:** Five catalogs in one marketplace · Products, with their details and sample data · Ctrl+U Subscribe · Ctrl+G Glossary search · Subscriptions

**CALLIE:**
> When I need data, I go shopping. Catalogs and Shop for Data brings together Egeria's glossaries, digital product catalogs, data dictionaries, business domains and root collections. Pressing Enter on a catalog shows what's inside it: families of products, and the products in each. Here's the list of our locations, with everything I need to know about it, and the first rows of its data, so I can see what I'd be getting. It's just what I need to map our trial sites, so Control U subscribes to it, and Egeria links the subscription to the product, and to me. Back in the shop, Control G searches the glossary terms; let's look for hospital. And my subscriptions are always listed under Subscriptions in the menu.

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
**On screen:** Work with Projects: open Implement the GHG Calculators: details, Erin's post, the team, Tessa's requirement. Ctrl+L: part of Add the sustainability information supply chain, expanded with Space to the Sustainability Bootstrap Project; needed by two others. Back to the list, Ctrl+T: StudyProject "Oncology Treatment Response Study", Callie as Leader, Ctrl+S.

**Callouts:** Details, blog, team, resources and comments · Ctrl+L Linked projects: hierarchy and dependencies · Ctrl+T Create a project · Find and join projects

**CALLIE:**
> Work with Projects lists the projects I belong to, and helps me find others to join. This is the GHG calculators project, which I manage. It opens straight away, and each list fills in as Egeria answers. At the top are its details, such as its status, its dates and its mission. Below are its blog, its team, its resources and its comments, where Tessa has asked us to include laboratory energy use. Control L shows the linked projects: what this one is part of, any sub-projects, and the projects that depend on it. I can follow the chain as far as it goes, and open any of them. To start something new, Control T creates a project. Here's a study for our oncology treatment response model, with me as its leader.

---

## 8. Leading a Project

**Recording:** `scenes/scene8_leading_a_project.tape`  
**On screen:** The study project (created off camera by `seed_demo_data.py --study-project`). Ctrl+E: Active, On Track, Started today and a note; the details and the blog both show it. Ctrl+N on the members list adds Tessa Tube as Contributor. Ctrl+A, Ctrl+N: the role Model Reviewer. Ctrl+T opens Edit Project, then Escape.

**Callouts:** Ctrl+E Record progress, posted to the blog · Ctrl+N Add members / Ctrl+A Project roles · Ctrl+T Edit the details · Leaders only, and always at least one

**CALLIE:**
> Because I lead this study, I can run it from right here. Control E records progress. I'll make it active, say it's on track, switch on started today, and add a note. The details change, and the same update is posted to the project's blog, so everyone can follow along. With the members list selected, Control N adds someone to the team. I'll find Tessa Tube, and add her as a contributor. Control A opens the project's roles, where I can define a role, like model reviewer, and appoint people to it. And Control T edits any of the details. Only a project's leaders can make these changes, and it always keeps at least one.

---

## 9. Working with Teams

**Recording:** `scenes/scene9_teams.tape`  
**On screen:** Work with Teams: open Clinical Trials Team (NA): members down to Tessa Tube (Leader), her post, Peter Profile's comment. Ctrl+L: the hierarchy from Coco Pharmaceuticals Ltd. Back to the list, Ctrl+T: Oncology Modelling Team. Open it, Ctrl+N adds Peter Profile, Ctrl+A its roles, Ctrl+L then Ctrl+T makes it part of the Salk Lab Team.

**Callouts:** Members, roles, blog and comments · Ctrl+L Hierarchy, from the top of the company down · Ctrl+T Create a team and lead it · Members, named roles and parent team

**CALLIE:**
> Teams work the same way. Here's the Clinical Trials Team, led by Tessa Tube, with its members, its roles, its blog and its comments. Tessa has posted that the week twelve results are in, and anyone can post, comment or give feedback. Control L shows where the team sits, from the top of Coco Pharmaceuticals right down to us. I can find other teams and join them, or start one of my own. Control T creates the Oncology Modelling Team, and I'm its leader. So now I can add Peter Profile as a member, give the team its own named roles, and choose which team it's part of: the Salk Lab Team.

---

## 10. My Network & Feedback

**Recording:** `scenes/scene10_network_feedback.tape`  
**On screen:** My Network: Ctrl+O on Tessa Tube shows her contact details. Search "Faith", select Faith Broker, nickname and note, Add to Network. Ctrl+F opens the feedback form, with a comment typed in but not sent.

**Callouts:** Peers with nicknames and notes · Ctrl+O Person details · Ctrl+F Feedback from any screen

**CALLIE:**
> My Network is the people I work with most. Control O shows a colleague's details, such as how to contact them. To add someone, I search by name, choose them, and add a nickname and a note about how we work together. Here's Faith Broker, our privacy officer. And if anything in My Profile could be better, Control F leaves feedback from any screen, stored in Egeria along with the screen I was on.

---

## 11. Technology Types, Profile & Browser

**Recording:** `scenes/scene11_tech_types_profile.tape`  
**On screen:** Technology Types → File System Directory: its template and the Survey Resource governance action process. Other Functions → Edit Profile.

**Callouts:** Templates and governance action processes · Edit Profile · serve_my_profile in a browser

**CALLIE:**
> For more technical colleagues, Technology Types browses every kind of technology Egeria understands. Selecting one shows its catalog templates, for creating new elements, and the governance action processes it supports, which I can start from right here. Edit Profile keeps my own details up to date. And My Profile also runs in a web browser, with serve my profile.

---

## 12. Wrap-Up & Call to Action

**On screen:** Callie to camera; closing slide.

**Callouts:** Launch: uv run my_profile · Browser: uv run serve_my_profile

**CALLIE:**
> That's the latest My Profile: my roles, teams, communities, projects and colleagues, my data shopping and my everyday curation, all in one place, all kept in Egeria, and all just a few keystrokes away. It's open source, in the egeria-python project. Run my profile, connect it to the Coco Pharmaceuticals demo, and try it for yourself. Thanks for watching!
