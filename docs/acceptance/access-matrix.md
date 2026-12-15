# Who may ask for what

Every route of the engine, asked as every role. Written by `python -m tests.access_matrix.write` from the live route list and the product's own answers; do not edit it. The tests in `engine/tests/access_matrix` fail when a route has no row or a row is no longer true.

| Word | What it means |
|---|---|
| yes | Answered as it is for the group CFO. For a change: the role may ask; the object then decides (its owner, its members, the figure it is on). |
| cut | Answered with what this person's access covers: fewer rows, no figures, or their own things. |
| none | The CFO's object does not exist for them. Where the CFO has `none` too, this run had no such object. |
| - | Refused: not in their role, or the figure is outside their access. |

| Column | Who | What the role opens |
|---|---|---|
| Group CFO | rania | export on cash, receivables, close and work; view on the rest; the whole group |
| CEO | yusuf | view on everything; the whole group |
| Finance manager | omar | view on everything, export on close; the whole group |
| Receivables, one company | hana | export on receivables; one company |
| Head of department, one company | karim | tracked on receivables, projects and work; one department |
| Project lead, one project | layla | tracked on receivables, projects and work; one project |
| Team member | yousef | tracked on their own project's work; no Data permission |
| Data administrator | nadia | no figure at all; administers access and sources |
| Group CFO, previewing head of department | rania | what that role opens, and no change |
| No position | yousef | signed in, no position |
| Not signed in | nobody | no token |

An object in this run belongs to the CFO, except one room, which the finance manager owns and the CFO is in. Figures are asked for the whole group unless the route says otherwise.

## The product API, `/api/data/v1`

197 routes.

| Route | Needs | Group CFO | CEO | Finance manager | Receivables, one company | Head of department, one company | Project lead, one project | Team member | Data administrator | Group CFO, previewing head of department | No position | Not signed in |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| GET `/access/domains/{domain}/who` | part:admin | yes | - | - | - | - | - | - | cut | - | - | - |
| GET `/access/mappings` | part:admin | yes | - | - | - | - | - | - | yes | - | - | - |
| PUT `/access/mappings/{kind}/{brain_id}` | part:admin | yes | - | - | - | - | - | - | yes | - | - | - |
| GET `/access/me` | signed_in | yes | cut | cut | cut | cut | cut | cut | cut | cut | cut | - |
| GET `/access/people` | signed_in | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes | - |
| GET `/access/people/{person_id}/effective` | part:admin | yes | - | - | - | - | - | - | yes | - | - | - |
| GET `/access/personas` | signed_in | yes | yes | yes | yes | yes | yes | cut | cut | cut | yes | - |
| GET `/access/presets` | part:admin | yes | - | - | - | - | - | - | yes | - | - | - |
| GET `/access/roles` | part:admin | yes | - | - | - | - | - | - | cut | - | - | - |
| POST `/access/roles` | part:admin | yes | - | - | - | - | - | - | yes | - | - | - |
| PATCH `/access/roles/{role_id}/grants` | part:admin | yes | - | - | - | - | - | - | yes | - | - | - |
| GET `/admin/kpis` | part:certify or admin | yes | - | yes | - | - | - | - | cut | - | - | - |
| POST `/admin/kpis/{kpi_id}:certify` | part:certify | yes | - | yes | - | - | - | - | - | - | - | - |
| GET `/admin/loads` | part:sources | - | - | cut | - | - | - | - | cut | - | - | - |
| GET `/admin/loads/{load_id}/controls` | part:sources | - | - | cut | - | - | - | - | cut | - | - | - |
| POST `/admin/loads/{load_id}:activate` | part:sources | - | - | yes | - | - | - | - | yes | - | - | - |
| GET `/admin/mappings/suggestions` | part:admin | yes | - | - | - | - | - | - | yes | - | - | - |
| GET `/admin/schedule` | part:sources | - | - | cut | - | - | - | - | cut | - | - | - |
| PUT `/admin/schedule/{connection_id}` | part:sources | - | - | yes | - | - | - | - | yes | - | - | - |
| GET `/admin/source-changes` | part:certify | yes | - | yes | - | - | - | - | - | - | - | - |
| POST `/admin/source-changes/{item_id}:explain` | part:certify | yes | - | yes | - | - | - | - | - | - | - | - |
| POST `/ask` | signed_in | yes | yes | yes | - | - | - | - | - | - | - | - |
| GET `/ask/answers/{answer_id}` | signed_in | yes | none | none | none | none | none | none | none | none | none | - |
| GET `/ask/answers/{answer_id}/reference` | signed_in | yes | none | none | none | none | none | none | none | none | none | - |
| GET `/ask/suggestions` | signed_in | yes | yes | yes | cut | cut | cut | cut | cut | cut | cut | - |
| POST `/ask/tiles` | signed_in | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| GET `/audit` | part:admin | yes | - | - | - | - | - | - | yes | - | - | - |
| GET `/board-subscriptions` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | yes | - | - |
| DELETE `/board-subscriptions/{subscription_id}` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| POST `/board-subscriptions/{subscription_id}:restore` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| GET `/boards` | part:boards | yes | cut | cut | cut | cut | cut | cut | - | cut | - | - |
| POST `/boards` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| GET `/boards/deleted` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | yes | - | - |
| GET `/boards/designs/{job_id}` | part:boards | yes | none | none | none | none | none | none | - | none | - | - |
| GET `/boards/exports/{job_id}` | part:boards | yes | none | none | none | none | none | none | - | none | - | - |
| GET `/boards/others` | part:admin | yes | - | - | - | - | - | - | cut | - | - | - |
| GET `/boards/places` | part:boards | yes | yes | yes | cut | cut | cut | cut | - | cut | - | - |
| DELETE `/boards/{board_id}` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| GET `/boards/{board_id}` | part:boards | yes | none | none | none | none | none | none | - | none | - | - |
| PATCH `/boards/{board_id}` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| GET `/boards/{board_id}/audience` | part:boards | yes | none | none | none | none | none | none | - | none | - | - |
| GET `/boards/{board_id}/copies` | part:boards | yes | none | none | none | none | none | none | - | none | - | - |
| GET `/boards/{board_id}/filter-sets` | part:boards | yes | none | none | none | none | none | none | - | none | - | - |
| POST `/boards/{board_id}/filter-sets` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| DELETE `/boards/{board_id}/filter-sets/{set_id}` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| PATCH `/boards/{board_id}/filter-sets/{set_id}` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| POST `/boards/{board_id}/filter-sets/{set_id}:restore` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| POST `/boards/{board_id}/pages` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| DELETE `/boards/{board_id}/pages/{page_id}` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| PATCH `/boards/{board_id}/pages/{page_id}` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| POST `/boards/{board_id}/pages/{page_id}/widgets` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| DELETE `/boards/{board_id}/pages/{page_id}/widgets/{tile_id}` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| PATCH `/boards/{board_id}/pages/{page_id}/widgets/{tile_id}` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| POST `/boards/{board_id}/pages/{page_id}:move` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| POST `/boards/{board_id}/pages/{page_id}:restore` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| PUT `/boards/{board_id}/subscription` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| GET `/boards/{board_id}/versions` | part:boards | yes | none | none | none | none | none | none | - | none | - | - |
| POST `/boards/{board_id}/widgets/{tile_id}:restore` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| POST `/boards/{board_id}:apply` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| POST `/boards/{board_id}:certify` | part:boards | yes | - | yes | - | - | - | - | - | - | - | - |
| POST `/boards/{board_id}:default` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| POST `/boards/{board_id}:duplicate` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| POST `/boards/{board_id}:export` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| POST `/boards/{board_id}:follow` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| POST `/boards/{board_id}:publish` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| POST `/boards/{board_id}:restore` | part:boards or admin | yes | yes | yes | yes | yes | yes | yes | yes | - | - | - |
| POST `/boards/{board_id}:restore-version` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| POST `/boards/{board_id}:shape` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| POST `/boards/{board_id}:template` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| POST `/boards/{board_id}:transfer` | part:boards or admin | yes | yes | yes | yes | yes | yes | yes | yes | - | - | - |
| POST `/boards/{board_id}:uncertify` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| POST `/boards/{board_id}:unfollow` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| POST `/boards/{board_id}:unpublish` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| POST `/boards:from-sentence` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| POST `/boards:from-template` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| GET `/cases` | signed_in | yes | yes | yes | cut | cut | cut | cut | cut | cut | cut | - |
| GET `/cases/{case_id}` | signed_in | yes | yes | yes | none | none | none | none | none | none | none | - |
| POST `/cases/{case_id}:decide` | signed_in | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| POST `/cases/{case_id}:rerun` | signed_in | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| POST `/claims` | part:evidence | yes | yes | yes | yes | yes | yes | - | - | - | - | - |
| DELETE `/claims/{claim_id}` | part:evidence | yes | yes | yes | yes | yes | yes | - | - | - | - | - |
| POST `/claims/{claim_id}:restore` | part:evidence | yes | yes | yes | yes | yes | yes | - | - | - | - | - |
| GET `/deleted` | signed_in | yes | cut | cut | cut | cut | cut | cut | yes | cut | cut | - |
| POST `/deleted/{type}/{object_id}:restore` | signed_in | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| GET `/dimensions` | signed_in | yes | yes | yes | cut | cut | cut | cut | yes | cut | cut | - |
| POST `/evidence-packs` | signed_in | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| GET `/evidence-packs/{pack_id}` | signed_in | yes | none | none | none | none | none | none | none | none | none | - |
| GET `/evidence-packs/{pack_id}/download` | signed_in | none | none | none | none | none | none | none | none | none | none | - |
| GET `/evidence/context` | signed_in | yes | yes | cut | - | - | - | - | - | - | - | - |
| GET `/evidence/figure` | signed_in | yes | yes | yes | cut | cut | cut | cut | cut | cut | cut | - |
| GET `/evidence/tracked` | signed_in | yes | yes | yes | cut | cut | cut | cut | cut | cut | cut | - |
| GET `/figures` | signed_in | yes | yes | yes | - | - | - | - | - | - | - | - |
| GET `/figures/transactions` | signed_in | yes | yes | yes | cut | - | - | - | - | - | - | - |
| GET `/home/daily` | signed_in | yes | yes | yes | yes | cut | cut | cut | cut | cut | cut | - |
| GET `/home/followed` | signed_in | yes | cut | cut | cut | cut | cut | cut | cut | cut | cut | - |
| GET `/home/needs-you` | signed_in | yes | cut | cut | cut | cut | cut | cut | cut | cut | cut | - |
| GET `/home/summary` | signed_in | yes | cut | cut | cut | cut | cut | cut | cut | cut | cut | - |
| GET `/kpis` | signed_in | yes | yes | yes | cut | cut | cut | cut | cut | cut | cut | - |
| GET `/kpis/{kpi_id}` | signed_in | yes | yes | yes | cut | cut | cut | cut | cut | cut | cut | - |
| GET `/lenses` | part:lens | yes | yes | yes | cut | - | - | - | - | - | - | - |
| POST `/lenses` | part:lens | yes | yes | yes | yes | - | - | - | - | - | - | - |
| DELETE `/lenses/{lens_id}` | part:lens | yes | yes | yes | yes | - | - | - | - | - | - | - |
| GET `/lenses/{lens_id}` | part:lens | yes | yes | yes | cut | - | - | - | - | - | - | - |
| PATCH `/lenses/{lens_id}` | part:lens | yes | yes | yes | yes | - | - | - | - | - | - | - |
| POST `/lenses/{lens_id}:approve` | part:lensManage | yes | - | yes | yes | - | - | - | - | - | - | - |
| POST `/lenses/{lens_id}:pause` | part:lens | yes | yes | yes | yes | - | - | - | - | - | - | - |
| POST `/lenses/{lens_id}:reject` | part:lensManage | yes | - | yes | yes | - | - | - | - | - | - | - |
| POST `/lenses/{lens_id}:restore` | part:lens | yes | yes | yes | yes | - | - | - | - | - | - | - |
| POST `/lenses/{lens_id}:resume` | part:lens | yes | yes | yes | yes | - | - | - | - | - | - | - |
| POST `/mcp` | signed_in | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| GET `/me/alerts` | signed_in | yes | cut | cut | cut | cut | cut | cut | cut | cut | cut | - |
| POST `/me/alerts` | signed_in | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| GET `/me/alerts/recipients` | signed_in | yes | cut | cut | - | - | - | - | - | - | - | - |
| DELETE `/me/alerts/{alert_id}` | owner:alert | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| PATCH `/me/alerts/{alert_id}` | owner:alert | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| POST `/me/alerts/{alert_id}:restore` | owner:alert | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| GET `/me/lens-subscriptions` | signed_in | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes | - |
| POST `/me/lens-subscriptions` | part:lens | yes | yes | yes | yes | - | - | - | - | - | - | - |
| DELETE `/me/lens-subscriptions/{lens_id}/{widget}` | signed_in | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| GET `/me/watches` | signed_in | yes | cut | cut | cut | cut | cut | cut | cut | cut | cut | - |
| POST `/me/watches` | signed_in | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| DELETE `/me/watches/{watch_id}` | owner:watch | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| PATCH `/me/watches/{watch_id}` | owner:watch | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| POST `/me/watches/{watch_id}:restore` | owner:watch | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| GET `/meetings/{meeting_id}/claims` | part:evidence | none | none | none | none | none | none | - | - | none | - | - |
| POST `/meetings/{meeting_id}/claims:check` | part:evidence | yes | yes | yes | yes | yes | yes | - | - | - | - | - |
| GET `/playbooks` | signed_in | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes | - |
| POST `/playbooks` | part:playbooks | yes | - | yes | - | yes | - | - | - | - | - | - |
| PATCH `/playbooks/{playbook_id}` | part:playbooks | yes | - | yes | - | yes | - | - | - | - | - | - |
| POST `/playbooks/{playbook_id}:restore` | part:playbooks | yes | - | yes | - | yes | - | - | - | - | - | - |
| POST `/playbooks/{playbook_id}:retire` | part:playbooks | yes | - | yes | - | yes | - | - | - | - | - | - |
| GET `/rooms` | part:rooms | yes | cut | yes | cut | cut | cut | - | - | cut | - | - |
| POST `/rooms` | part:rooms | yes | yes | yes | yes | yes | yes | - | - | - | - | - |
| GET `/rooms/filing-options` | part:rooms | yes | yes | yes | yes | yes | yes | - | - | yes | - | - |
| GET `/rooms/meeting-series` | part:rooms | yes | yes | yes | yes | yes | yes | - | - | yes | - | - |
| DELETE `/rooms/{room_id}` | part:rooms | yes | yes | yes | yes | yes | yes | - | - | - | - | - |
| GET `/rooms/{room_id}` | part:rooms | yes | - | cut | - | - | - | - | - | - | - | - |
| PATCH `/rooms/{room_id}` | part:rooms | yes | yes | yes | yes | yes | yes | - | - | - | - | - |
| POST `/rooms/{room_id}/decision` | part:rooms | yes | yes | yes | yes | yes | yes | - | - | - | - | - |
| POST `/rooms/{room_id}/decision:agree` | part:rooms | yes | yes | yes | yes | yes | yes | - | - | - | - | - |
| POST `/rooms/{room_id}/decision:disagree` | part:rooms | yes | yes | yes | yes | yes | yes | - | - | - | - | - |
| POST `/rooms/{room_id}/decision:restore` | part:rooms | yes | yes | yes | yes | yes | yes | - | - | - | - | - |
| POST `/rooms/{room_id}/decision:withdraw` | part:rooms | yes | yes | yes | yes | yes | yes | - | - | - | - | - |
| GET `/rooms/{room_id}/events` | part:rooms | yes | yes | yes | yes | yes | yes | - | - | - | - | - |
| DELETE `/rooms/{room_id}/meeting` | part:rooms | yes | yes | yes | yes | yes | yes | - | - | - | - | - |
| PUT `/rooms/{room_id}/meeting` | part:rooms | yes | yes | yes | yes | yes | yes | - | - | - | - | - |
| POST `/rooms/{room_id}/members` | part:rooms | yes | yes | yes | yes | yes | yes | - | - | - | - | - |
| DELETE `/rooms/{room_id}/members/{person}` | part:rooms | yes | yes | yes | yes | yes | yes | - | - | - | - | - |
| POST `/rooms/{room_id}/members/{person}:restore` | part:rooms | yes | yes | yes | yes | yes | yes | - | - | - | - | - |
| GET `/rooms/{room_id}/messages` | part:rooms | yes | - | yes | - | - | - | - | - | - | - | - |
| POST `/rooms/{room_id}/messages` | part:rooms | yes | yes | yes | yes | yes | yes | - | - | - | - | - |
| DELETE `/rooms/{room_id}/messages/{message_id}` | part:rooms | yes | yes | yes | yes | yes | yes | - | - | - | - | - |
| PATCH `/rooms/{room_id}/messages/{message_id}` | part:rooms | yes | yes | yes | yes | yes | yes | - | - | - | - | - |
| POST `/rooms/{room_id}/messages/{message_id}/evidence` | part:rooms | yes | yes | yes | yes | yes | yes | - | - | - | - | - |
| POST `/rooms/{room_id}/messages/{message_id}:check` | part:rooms | yes | yes | yes | yes | yes | yes | - | - | - | - | - |
| POST `/rooms/{room_id}/messages/{message_id}:restore` | part:rooms | yes | yes | yes | yes | yes | yes | - | - | - | - | - |
| GET `/rooms/{room_id}/pre-read` | part:rooms | yes | - | yes | - | - | - | - | - | - | - | - |
| GET `/rooms/{room_id}/tasks` | part:rooms | yes | - | yes | - | - | - | - | - | - | - | - |
| POST `/rooms/{room_id}:archive` | part:rooms | yes | yes | yes | yes | yes | yes | - | - | - | - | - |
| POST `/rooms/{room_id}:close` | part:rooms | yes | yes | yes | yes | yes | yes | - | - | - | - | - |
| POST `/rooms/{room_id}:handover` | part:rooms | yes | yes | yes | yes | yes | yes | - | - | - | - | - |
| POST `/rooms/{room_id}:read` | part:rooms | yes | yes | yes | yes | yes | yes | - | - | - | - | - |
| POST `/rooms/{room_id}:reopen` | part:rooms | yes | yes | yes | yes | yes | yes | - | - | - | - | - |
| POST `/rooms/{room_id}:restore` | part:rooms | yes | yes | yes | yes | yes | yes | - | - | - | - | - |
| GET `/search` | signed_in | yes | cut | yes | cut | cut | cut | cut | cut | cut | cut | - |
| GET `/signals` | part:lens | yes | yes | yes | cut | - | - | - | - | - | - | - |
| GET `/signals/monday` | part:lens | yes | yes | yes | cut | - | - | - | - | - | - | - |
| GET `/signals/{signal_id}` | part:lens | yes | yes | yes | none | - | - | - | - | - | - | - |
| POST `/signals/{signal_id}:acknowledge` | part:lens | yes | yes | yes | yes | - | - | - | - | - | - | - |
| POST `/signals/{signal_id}:dismiss` | part:lens | yes | yes | yes | yes | - | - | - | - | - | - | - |
| POST `/signals/{signal_id}:reopen` | part:lens | yes | yes | yes | yes | - | - | - | - | - | - | - |
| POST `/signals/{signal_id}:snooze` | part:lens | yes | yes | yes | yes | - | - | - | - | - | - | - |
| GET `/tasks` | signed_in | yes | cut | cut | cut | cut | cut | cut | cut | cut | cut | - |
| GET `/tasks/{ref}` | signed_in | yes | cut | cut | none | none | none | none | none | none | none | - |
| DELETE `/tasks/{ref}/evidence-description` | signed_in | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| GET `/tasks/{ref}/evidence-description` | signed_in | yes | yes | yes | none | none | none | none | none | none | none | - |
| PUT `/tasks/{ref}/evidence-description` | signed_in | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| GET `/tasks/{ref}/evidence-description:draft` | signed_in | yes | - | - | none | none | none | none | none | none | none | - |
| POST `/tasks/{ref}/evidence-description:restore` | signed_in | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| POST `/tasks/{ref}:check` | signed_in | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| POST `/tasks/{ref}:override` | signed_in | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| GET `/templates` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | yes | - | - |
| DELETE `/templates/{template_id}` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| POST `/templates/{template_id}:restore` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| GET `/tracked-tasks` | signed_in | yes | yes | yes | cut | cut | cut | cut | cut | cut | cut | - |
| POST `/tracked-tasks` | signed_in | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| GET `/tracked-tasks/suggest` | signed_in | yes | yes | yes | - | - | - | - | - | - | - | - |
| GET `/tracked-tasks/{tracked_id}` | signed_in | yes | yes | yes | none | none | none | none | none | none | none | - |
| POST `/tracked-tasks/{tracked_id}:watch` | signed_in | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| PUT `/weekly-brief/subscription` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| GET `/widgets` | signed_in | yes | cut | cut | cut | cut | cut | cut | cut | cut | cut | - |
| GET `/widgets/{widget_id}` | signed_in | yes | yes | yes | cut | cut | cut | cut | cut | cut | cut | - |
| GET `/widgets/{widget_id}/data` | signed_in | yes | yes | yes | - | - | - | - | - | - | - | - |
| GET `/widgets/{widget_id}/rows/{row:path}/transactions` | part:boards | none | none | none | none | - | - | - | - | - | - | - |
| POST `/widgets/{widget_id}:export` | signed_in | yes | - | - | - | - | - | - | - | - | - | - |
| GET `/work-tiles` | part:boards | yes | yes | yes | cut | cut | cut | cut | - | cut | - | - |
| GET `/work-tiles/{widget_id}/data` | part:boards | yes | yes | - | yes | yes | yes | yes | - | - | - | - |

## The engine API, `/api/v1`

79 routes.

| Route | Needs | Group CFO | CEO | Finance manager | Receivables, one company | Head of department, one company | Project lead, one project | Team member | Data administrator | Group CFO, previewing head of department | No position | Not signed in |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| GET `/alerts` | signed_in | yes | cut | cut | cut | cut | cut | cut | cut | cut | cut | - |
| POST `/briefs/daily` | signed_in | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| GET `/briefs/today` | signed_in | yes | none | none | none | none | none | none | none | none | none | - |
| POST `/briefs/{brief_id}/exports` | signed_in | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| GET `/catalog` | signed_in | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes | - |
| POST `/charts/drill` | signed_in | yes | yes | yes | yes | - | - | - | - | - | - | - |
| POST `/claims/recheck` | signed_in | yes | yes | yes | - | - | - | - | - | - | - | - |
| GET `/context` | signed_in | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes | - |
| GET `/controls` | part:sources or certify | yes | - | yes | - | - | - | - | cut | - | - | - |
| GET `/conversations` | signed_in | yes | cut | cut | cut | cut | cut | cut | cut | cut | cut | - |
| POST `/conversations` | signed_in | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| DELETE `/conversations/{conversation_id}` | signed_in | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| GET `/conversations/{conversation_id}` | signed_in | yes | none | none | none | none | none | none | none | none | none | - |
| POST `/conversations/{conversation_id}/messages` | signed_in | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| GET `/dashboards` | part:boards | yes | cut | cut | cut | cut | cut | cut | - | cut | - | - |
| POST `/dashboards` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| POST `/dashboards/from-template` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| GET `/dashboards/library` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | yes | - | - |
| GET `/dashboards/standard/{template_id}` | signed_in | yes | yes | yes | cut | cut | cut | cut | cut | cut | cut | - |
| POST `/dashboards/standard/{template_id}/exports` | signed_in | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| GET `/dashboards/templates` | signed_in | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes | - |
| DELETE `/dashboards/{dashboard_id}` | owner:dashboard | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| GET `/dashboards/{dashboard_id}` | part:boards | yes | none | none | none | none | none | none | - | none | - | - |
| PATCH `/dashboards/{dashboard_id}` | owner:dashboard | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| POST `/dashboards/{dashboard_id}/edits` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| POST `/dashboards/{dashboard_id}/exports` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| GET `/dashboards/{dashboard_id}/render` | part:boards | yes | none | none | none | none | none | none | - | none | - | - |
| GET `/dashboards/{dashboard_id}/revisions` | part:boards | yes | none | none | none | none | none | none | - | none | - | - |
| POST `/dashboards/{dashboard_id}/revisions` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| GET `/data/status` | signed_in | yes | cut | yes | cut | cut | cut | cut | yes | cut | cut | - |
| POST `/drill` | signed_in | yes | yes | yes | cut | - | - | - | - | - | - | - |
| POST `/drill/export` | signed_in | yes | - | - | yes | - | - | - | - | - | - | - |
| POST `/elements/render` | signed_in | yes | yes | yes | - | - | - | - | - | - | - | - |
| GET `/exports` | signed_in | yes | cut | cut | cut | cut | cut | cut | cut | cut | cut | - |
| GET `/exports/{export_id}/download` | signed_in | none | none | none | none | none | none | none | none | none | none | - |
| GET `/filters` | signed_in | yes | yes | yes | cut | cut | cut | cut | yes | cut | cut | - |
| GET `/filters/values` | signed_in | yes | yes | yes | cut | cut | cut | cut | cut | cut | cut | - |
| GET `/findings` | part:lens | yes | yes | yes | cut | - | - | - | - | - | - | - |
| GET `/findings/{finding_id}` | part:lens | yes | yes | yes | none | - | - | - | - | - | - | - |
| POST `/findings/{finding_id}/acknowledge` | part:lens | yes | yes | yes | yes | - | - | - | - | - | - | - |
| POST `/findings/{finding_id}/dismiss` | part:lens | yes | yes | yes | yes | - | - | - | - | - | - | - |
| GET `/health/live` | public | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes |
| GET `/health/ready` | public | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes |
| POST `/insights` | signed_in | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| GET `/integrations/connections` | part:sources | - | - | cut | - | - | - | - | cut | - | - | - |
| POST `/integrations/connections` | part:sources | - | - | yes | - | - | - | - | yes | - | - | - |
| DELETE `/integrations/connections/{connection_id}` | part:sources | - | - | yes | - | - | - | - | yes | - | - | - |
| GET `/integrations/connections/{connection_id}` | part:sources | - | - | none | - | - | - | - | none | - | - | - |
| PATCH `/integrations/connections/{connection_id}` | part:sources | - | - | yes | - | - | - | - | yes | - | - | - |
| POST `/integrations/connections/{connection_id}/sync` | part:sources | - | - | yes | - | - | - | - | yes | - | - | - |
| POST `/integrations/connections/{connection_id}/test` | part:sources | - | - | yes | - | - | - | - | yes | - | - | - |
| GET `/integrations/connectors` | part:sources | - | - | cut | - | - | - | - | cut | - | - | - |
| GET `/jobs/{job_id}` | signed_in | yes | none | none | none | none | none | none | none | none | none | - |
| GET `/jobs/{job_id}/events` | signed_in | yes | none | none | none | none | none | none | none | none | none | - |
| POST `/jobs/{job_id}/retry` | signed_in | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| GET `/lenses` | part:lens | yes | yes | yes | cut | - | - | - | - | - | - | - |
| GET `/lenses/{lens_id}` | part:lens | yes | yes | yes | cut | - | - | - | - | - | - | - |
| POST `/lenses/{lens_id}/run` | part:lens | yes | yes | yes | yes | - | - | - | - | - | - | - |
| GET `/loads` | signed_in | yes | cut | yes | cut | cut | cut | cut | yes | cut | cut | - |
| POST `/loads/{publication_id}/activate` | part:sources | - | - | yes | - | - | - | - | yes | - | - | - |
| GET `/me` | signed_in | yes | cut | cut | cut | cut | cut | cut | cut | cut | cut | - |
| GET `/messages/{message_id}` | signed_in | yes | none | none | none | none | none | none | none | none | none | - |
| POST `/metrics/query` | signed_in | yes | yes | yes | - | - | - | - | - | - | - | - |
| GET `/pins` | part:boards | yes | cut | cut | cut | cut | cut | cut | - | cut | - | - |
| POST `/pins` | part:boards | yes | yes | yes | yes | yes | yes | yes | - | - | - | - |
| DELETE `/pins/{pin_id}` | owner:pin | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| PATCH `/pins/{pin_id}` | owner:pin | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| GET `/profile` | signed_in | yes | cut | cut | cut | cut | cut | cut | cut | cut | cut | - |
| GET `/queries/{query_id}` | signed_in | yes | none | none | none | none | none | none | none | none | none | - |
| GET `/report-templates` | signed_in | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes | - |
| GET `/reports` | signed_in | yes | cut | cut | cut | cut | cut | cut | cut | cut | cut | - |
| POST `/reports` | signed_in | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| GET `/reports/{report_id}` | signed_in | yes | none | none | none | none | none | none | none | none | none | - |
| POST `/reports/{report_id}/exports` | signed_in | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| GET `/reports/{report_id}/revisions` | signed_in | yes | none | none | none | none | none | none | none | none | none | - |
| POST `/reports/{report_id}/revisions` | signed_in | yes | yes | yes | yes | yes | yes | yes | yes | - | yes | - |
| GET `/reports/{report_id}/revisions/{revision_id}` | signed_in | yes | none | none | none | none | none | none | none | none | none | - |
| GET `/watch` | part:sources or certify | yes | - | yes | - | - | - | - | yes | - | - | - |
| POST `/watch/{item_id}/explain` | part:certify | yes | - | yes | - | - | - | - | - | - | - | - |

## Everything else

5 routes.

| Route | Needs | Group CFO | CEO | Finance manager | Receivables, one company | Head of department, one company | Project lead, one project | Team member | Data administrator | Group CFO, previewing head of department | No position | Not signed in |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| GET `/internal/v1/health` | internal | - | - | - | - | - | - | - | - | - | - | - |
| POST `/internal/v1/outbox:ack` | internal | - | - | - | - | - | - | - | - | - | - | - |
| POST `/internal/v1/outbox:claim` | internal | - | - | - | - | - | - | - | - | - | - | - |
| GET `/internal/v1/routes` | internal | - | - | - | - | - | - | - | - | - | - | - |
| GET `/metrics` | public | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes |
