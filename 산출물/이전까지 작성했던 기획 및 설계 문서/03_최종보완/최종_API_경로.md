# 최종 API 경로 목록

기준: requirements(20261223-045853).zip의 URL 등록 및 뷰 데코레이터 정적 추출. 요청·응답 상세는 초기 V5 및 실제 뷰/serializer 참조. 전체 호출 재검증을 의미하지 않는다. 내부 API는 외부 공개 대상이 아니다.

| Method | 경로 | 처리 함수 |
|---|---|---|
| GET | /api/v1/law-review/ | lawreview.views.overview |
| POST | /api/v1/law-review/sync/ | lawreview.views.sync |
| GET | /api/v1/law-review/preview/ | lawreview.views.preview |
| POST | /api/v1/law-review/preview/period/ | lawreview.views.period_preview |
| POST | /api/v1/law-review/preview/analyze/ | lawreview.views.analyze_preview |
| POST | /api/v1/law-review/preview/<int:pk>/decision/ | lawreview.views.decide_current_analysis |
| POST | /api/v1/law-review/analyze/ | lawreview.views.analyze |
| POST | /api/v1/law-review/<int:pk>/decision/ | lawreview.views.review |
| GET | /api/v1/auth/csrf/ | planner.accounts.csrf |
| POST | /api/v1/auth/signup/ | planner.accounts.signup |
| POST | /api/v1/auth/login/ | planner.accounts.login |
| POST | /api/v1/auth/logout/ | planner.accounts.logout |
| GET, PATCH | /api/v1/auth/me/ | planner.accounts.me |
| POST | /api/v1/auth/password/ | planner.accounts.change_password |
| POST | /api/v1/auth/deactivate/ | planner.accounts.deactivate |
| GET, POST | /api/v1/workplaces/ | planner.accounts.sites |
| GET, PATCH | /api/v1/workplaces/<int:wid>/ | planner.accounts.site |
| GET, POST | /api/v1/posts/ | planner.community.collection |
| GET, PATCH, DELETE | /api/v1/posts/<int:pk>/ | planner.community.detail |
| GET, POST | /api/v1/posts/<int:post_id>/comments/ | planner.community.collection |
| GET, PATCH, DELETE | /api/v1/posts/<int:post_id>/comments/<int:pk>/ | planner.community.detail |
| GET, POST | /api/v1/workplaces/<int:wid>/posts/ | planner.community.collection |
| GET, PATCH, DELETE | /api/v1/workplaces/<int:wid>/posts/<int:pk>/ | planner.community.detail |
| GET, POST | /api/v1/workplaces/<int:wid>/posts/<int:post_id>/comments/ | planner.community.collection |
| GET, PATCH, DELETE | /api/v1/workplaces/<int:wid>/posts/<int:post_id>/comments/<int:pk>/ | planner.community.detail |
| GET | /api/v1/datasets/ | planner.datasets.datasets |
| GET | /api/v1/datasets/<int:did>/scenarios/ | planner.datasets.scenarios |
| GET | /api/v1/datasets/scenarios/<int:pk>/ | planner.datasets.scenario |
| GET | /api/v1/datasets/recommendations/ | planner.datasets.recommendations |
| GET, POST, DELETE, PUT | /api/v1/datasets/references/ | planner.datasets.references |
| GET, POST, PATCH, DELETE | /api/v1/datasets/workspace/ | planner.workspaces.workspace |
| GET | /api/v1/law-versions/ | planner.laws.laws |
| GET | /api/v1/law-versions/<int:pk>/ | planner.laws.laws |
| POST | /api/v1/auth/invitations/accept/ | planner.invitations.accept_invitation |
| POST | /api/v1/workplaces/<int:wid>/invitations/ | planner.invitations.send_invitation |
| POST | /api/v1/workplaces/<int:wid>/rules/<int:pk>/approve/ | planner.crud.approve_rule |
| POST | /api/v1/workplaces/<int:wid>/company-policies/<int:pk>/end/ | planner.crud.end_policy |
| GET, PATCH | /api/v1/workplaces/<int:wid>/environment/ | planner.crud.environment |
| GET, POST | /api/v1/workplaces/<int:wid>/memberships/ | planner.crud.collection |
| GET, POST | /api/v1/workplaces/<int:wid>/employees/ | planner.crud.collection |
| GET, POST | /api/v1/workplaces/<int:wid>/shifts/ | planner.crud.collection |
| GET, POST | /api/v1/workplaces/<int:wid>/demands/ | planner.crud.collection |
| GET, POST | /api/v1/workplaces/<int:wid>/preferences/ | planner.crud.collection |
| GET, POST | /api/v1/workplaces/<int:wid>/availability/ | planner.crud.collection |
| GET, POST | /api/v1/workplaces/<int:wid>/company-policies/ | planner.crud.collection |
| GET, POST | /api/v1/workplaces/<int:wid>/rules/ | planner.crud.collection |
| GET, POST | /api/v1/workplaces/<int:wid>/schedules/ | planner.crud.collection |
| GET, POST | /api/v1/workplaces/<int:wid>/employees/<int:eid>/contracts/ | planner.crud.collection |
| GET, PATCH, DELETE | /api/v1/workplaces/<int:wid>/memberships/<int:pk>/ | planner.crud.detail |
| GET, PATCH, DELETE | /api/v1/workplaces/<int:wid>/employees/<int:pk>/ | planner.crud.detail |
| GET, PATCH, DELETE | /api/v1/workplaces/<int:wid>/shifts/<int:pk>/ | planner.crud.detail |
| GET, PATCH, DELETE | /api/v1/workplaces/<int:wid>/demands/<int:pk>/ | planner.crud.detail |
| GET, PATCH, DELETE | /api/v1/workplaces/<int:wid>/preferences/<int:pk>/ | planner.crud.detail |
| GET, PATCH, DELETE | /api/v1/workplaces/<int:wid>/availability/<int:pk>/ | planner.crud.detail |
| GET, PATCH, DELETE | /api/v1/workplaces/<int:wid>/company-policies/<int:pk>/ | planner.crud.detail |
| GET, PATCH, DELETE | /api/v1/workplaces/<int:wid>/rules/<int:pk>/ | planner.crud.detail |
| GET, PATCH, DELETE | /api/v1/workplaces/<int:wid>/schedules/<int:pk>/ | planner.crud.detail |
| GET, PATCH, DELETE | /api/v1/workplaces/<int:wid>/employees/<int:eid>/contracts/<int:pk>/ | planner.crud.detail |
| GET, POST | /api/v1/workplaces/<int:wid>/leave-grants/ | planner.leaves.grants |
| GET, POST | /api/v1/workplaces/<int:wid>/leaves/ | planner.leaves.leaves |
| POST | /api/v1/workplaces/<int:wid>/leaves/<int:pk>/analyze/ | planner.leaves.review |
| POST | /api/v1/workplaces/<int:wid>/leaves/<int:pk>/approve/ | planner.leaves.review |
| POST | /api/v1/workplaces/<int:wid>/leaves/<int:pk>/reject/ | planner.leaves.review |
| POST | /api/v1/workplaces/<int:wid>/leaves/<int:pk>/cancel/ | planner.leaves.review |
| GET | /api/v1/workplaces/<int:wid>/planning-summary/ | planner.solver.planning_summary |
| GET | /api/v1/workplaces/<int:wid>/schedule-options/ | planner.solver.schedule_options |
| GET | /api/v1/workplaces/<int:wid>/schedules/<int:sid>/versions/ | planner.solver.versions |
| DELETE | /api/v1/workplaces/<int:wid>/schedules/<int:sid>/versions/<int:vid>/ | planner.solver.discard_version |
| GET | /api/v1/workplaces/<int:wid>/schedules/<int:sid>/planning-history/ | planner.solver.planning_history |
| POST | /api/v1/workplaces/<int:wid>/schedules/<int:sid>/generate/ | planner.solver.generate |
| POST | /api/v1/workplaces/<int:wid>/schedules/<int:sid>/versions/<int:vid>/confirm/ | planner.solver.confirm |
| POST | /api/v1/workplaces/<int:wid>/schedules/<int:sid>/versions/<int:vid>/review/ | planner.solver.review_version |
| GET | /api/v1/workplaces/<int:wid>/my-schedule/ | planner.solver.mine |
| GET | /api/v1/workplaces/<int:wid>/my-calendar/ | planner.solver.my_calendar |
| GET, POST | /api/v1/workplaces/<int:wid>/adjustments/ | planner.solver.adjustments |
| GET | /api/v1/workplaces/<int:wid>/adjustments/<int:aid>/ | planner.solver.detail |
| POST | /api/v1/workplaces/<int:wid>/adjustments/<int:aid>/calculate/ | planner.solver.calculate |
| POST | /api/v1/workplaces/<int:wid>/adjustments/<int:aid>/proposals/<int:pid>/select/ | planner.solver.select |
| POST | /api/v1/workplaces/<int:wid>/adjustments/<int:aid>/proposals/<int:pid>/consent/ | planner.solver.consent |
| POST | /api/v1/workplaces/<int:wid>/adjustments/<int:aid>/proposals/<int:pid>/finalize/ | planner.solver.calculate |
| GET | /api/v1/workplaces/<int:wid>/my-consents/ | planner.solver.consents |
| GET | /api/v1/workplaces/<int:wid>/data/ | planner.data_management.inventory |
| POST | /api/v1/workplaces/<int:wid>/data/employees/preview/ | planner.data_management.import_employees |
| POST | /api/v1/workplaces/<int:wid>/data/employees/import/ | planner.data_management.import_employees |
| GET | /api/v1/workplaces/<int:wid>/data/export/<slug:kind>/ | planner.data_management.export_data |
| GET | /api/v1/workplaces/<int:wid>/employees/<int:eid>/availability/ | planner.availability.overview |
| GET | /api/v1/workplaces/<int:wid>/rule-catalog/ | planner.rules.rule_catalog |
| GET | /api/v1/workplaces/<int:wid>/law-rules/ | planner.rules.law_rules |
| GET | /api/v1/workplaces/<int:wid>/law-rules/sources/ | planner.rules.law_sources |
| POST | /api/v1/workplaces/<int:wid>/law-rules/evaluation/ | planner.rules.law_evaluation |
| PUT, DELETE | /api/v1/workplaces/<int:wid>/law-rules/<str:kind>/ | planner.rules.law_rule |
| GET | /api/v1/workplaces/<int:wid>/policy-rules/ | planner.rules.company_rules |
| PUT, DELETE | /api/v1/workplaces/<int:wid>/policy-rules/<str:kind>/ | planner.rules.company_rule |
| GET, POST | /api/v1/workplaces/<int:wid>/holidays/ | planner.holidays.holidays |
| DELETE | /api/v1/workplaces/<int:wid>/holidays/<int:hid>/ | planner.holidays.holiday |
| POST | /api/v1/workplaces/<int:wid>/holidays/refresh/ | planner.holidays.holiday_refresh |
| POST | /internal/v1/solve | engine.api.main.solve |
| POST | /internal/v1/review | engine.api.main.review_schedule |
