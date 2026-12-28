# Source inventory

Static symbol index; an inventory is not a claim of line-by-line or runtime validation. Paths and lines refer to the working tree reviewed.

- `backend/app/__init__.py` (3 lines)

- `backend/app/access_policy/__init__.py` (0 lines)

- `backend/app/access_policy/models.py` (47 lines): RolePermissionSetting:16, ProjectPermissionSetting:31

- `backend/app/access_policy/router.py` (114 lines): role_matrix:25, set_role_permission:33, reset_role:43, person_projects:50, person_project_access:62, set_project_control:75, reset_section:95, my_permissions:108

- `backend/app/access_policy/schemas.py` (98 lines): RoleCellOut:9, RoleColumnOut:18, RoleMatrixOut:26, SwitchUpdate:30, PersonRef:36, PersonProjectOut:43, PersonProjectsOut:53, ControlOut:59, SectionOut:71, ProjectRef:78, PersonProjectAccessOut:84, MyPermissionsOut:91

- `backend/app/access_policy/service.py` (421 lines): _role_settings:50, role_matrix:64, _role_entity:92, _configurable_role:97, set_role_permission:107, reset_role:144, _person:167, _person_ref:180, _editable_person:184, _access_kind:188, _reaches:198, _customised_projects:202, person_projects:212, _project_for:239, _saved:256, _default:266, person_project_access:277, set_project_control:332, reset_section:387

- `backend/app/admin/__init__.py` (0 lines)

- `backend/app/admin/router.py` (173 lines): _one:35, _no_store:39, _with_invite:44, list_roles:64, list_users:72, create_user:108, get_user:128, update_user:134, deactivate_user:142, activate_user:150, create_invite:158

- `backend/app/admin/schemas.py` (158 lines): _assignable:11, AdminUserCreate:18, AdminUserUpdate:54, AdminProjectOut:99, AdminUserOut:105, AdminUserListOut:124, AdminRoleOut:132, InviteOut:140, AdminUserCreatedOut:153

- `backend/app/admin/service.py` (322 lines): _not_found:39, get_user:43, _email_taken:50, _check_organisation:57, _email_conflict:74, _ensure_another_admin:78, to_out:97, list_users:138, list_roles:186, _audit_value:211, create_user:216, update_user:251, set_active:293, new_invite:312

- `backend/app/api.py` (78 lines)

- `backend/app/attention/__init__.py` (0 lines)

- `backend/app/attention/models.py` (71 lines): AttentionType:24, AttentionState:30, _in:36, AttentionItem:40

- `backend/app/attention/router.py` (122 lines): list_items:38, create_item:55, get_item:70, update_item:79, resolve_item:93, archive_item:107, item_history:117

- `backend/app/attention/schemas.py` (92 lines): _clean:15, AttentionItemOut:22, AttentionListOut:36, AttentionCreate:45, AttentionUpdate:55, VersionBody:77, AttentionHistoryEntry:83, AttentionHistoryOut:91

- `backend/app/attention/service.py` (279 lines): _values:41, _conflict:45, _people:49, items_out:56, _live:79, open_count:85, list_items:98, get_item:117, _commit:126, _limit_error:134, create_item:142, _ensure_changeable:173, update_item:180, resolve_item:214, archive_item:238, history:258

- `backend/app/audit/__init__.py` (0 lines)

- `backend/app/audit/models.py` (33 lines): AuditEvent:12

- `backend/app/audit/router.py` (47 lines): list_audit_events:20

- `backend/app/audit/schemas.py` (31 lines): AuditPerson:8, AuditEventOut:14, AuditEventListOut:27

- `backend/app/audit/service.py` (96 lines): record_audit:16, list_events:43

- `backend/app/auth/__init__.py` (0 lines)

- `backend/app/auth/dependencies.py` (37 lines): get_current_user:16

- `backend/app/auth/emails.py` (108 lines): SentLink:22, _date:30, _html:34, invite_email:49, reset_email:72, send_invite:95

- `backend/app/auth/events.py` (45 lines): email_hash:20, _clean:24, security_event:29

- `backend/app/auth/invites.py` (164 lines): hash_token:29, invite_url:33, may_get_invite_link:39, issue_invite:48, invalid_invite:86, expired_invite:96, _open_invite:106, usable_invite:122, accept_invite:132, pending_invite_user_ids:150

- `backend/app/auth/permissions.py` (497 lines): Action:20, Resource:116, sees_all_projects:280, may_lead_projects:285, has_lead_rights:290, is_admin:296, is_manager:300, is_developer:304, is_account_manager:308, is_project_manager:312, is_client:326, joins_projects_condition:330, account_manager_condition:343, client_condition:348, pm_condition:353, manager_condition:358, admin_condition:363, works_on_tasks_condition:368, can:375, _built_in:402, require:484

- `backend/app/auth/policy.py` (368 lines): RolePermission:38, _cells:57, attach_role_policy:149, role_value:153, role_policy_allows:161, navigation_flags:177, ProjectControl:191, ControlSection:199, _c:214, action_overrides:359

- `backend/app/auth/providers/__init__.py` (0 lines)

- `backend/app/auth/providers/dev.py` (32 lines): unauthenticated:17, authenticate:21

- `backend/app/auth/providers/entra.py` (213 lines): _key_client:51, use_microsoft_sign_in:60, use_password_sign_in:68, bearer_token:76, is_microsoft_token:83, _verified_claims:93, _identity:127, _usable:137, _link:146, _create:168, user_for_claims:186, authenticate:211

- `backend/app/auth/providers/local.py` (28 lines): authenticate:15

- `backend/app/auth/rate_limit.py` (77 lines): _is_internal:21, client_ip:33, SlidingWindowLimiter:50

- `backend/app/auth/router.py` (352 lines): _to_user_out:48, auth_config:53, dev_users:75, me:88, _invalid_credentials:106, _check_rate_limit:111, login:126, forgot_password:202, accept_invite_link:244, invite_info:261, change_password:293, logout:344

- `backend/app/auth/schemas.py` (122 lines): UserOut:11, MembershipOut:20, MeOut:27, MicrosoftConfigOut:34, AuthConfigOut:44, ForgotPasswordIn:53, LoginIn:59, AcceptInviteIn:82, AcceptInviteOut:89, InviteInfoIn:93, InviteInfoOut:99, ChangePasswordIn:111, LoginOut:118

- `backend/app/auth/security.py` (85 lines): hash_password:20, verify_password:24, burn_password_check:35, create_access_token:43, read_access_token:69

- `backend/app/capacity/__init__.py` (0 lines)

- `backend/app/capacity/models.py` (107 lines): WorkspaceSchedule:31, UserSchedule:49, Reservation:67, MilestoneLateAlert:94

- `backend/app/capacity/router.py` (150 lines): _read_schedules:33, workload:39, capacity:47, get_workspace_schedule:64, set_workspace_schedule:71, get_personal_schedule:79, set_personal_schedule:88, clear_personal_schedule:97, list_reservations:109, create_reservation:120, update_reservation:131, archive_reservation:144

- `backend/app/capacity/schemas.py` (230 lines): _days:13, ScheduleIn:20, ScheduleOut:29, _date:39, ReservationCreate:43, ReservationUpdate:66, PersonRef:92, ProjectRef:98, ReservationOut:104, ProjectShare:118, Segment:124, WeekOut:141, PersonCapacity:151, CapacitySummary:171, CapacityOut:179, WorkloadCounts:194, WorkloadProject:203, WorkloadPerson:208, WorkloadSummary:213, WorkloadOut:224

- `backend/app/capacity/service.py` (764 lines): today:76, _invalid:80, _person:89, _project:93, _schedule:100, workspace_schedule:109, schedules_for:116, set_workspace_schedule:140, _staff_user:162, get_personal_schedule:169, set_personal_schedule:174, clear_personal_schedule:198, reservations_out:214, list_reservations:250, get_reservation:260, create_reservation:269, update_reservation:313, archive_reservation:350, status_of:364, _round:375, add_months:380, _Booking:393, _Plan:400, _shares:427, _days:440, _segments:444, _weeks:491, _plannable:520, _task_booking:530, capacity:547, _hours:640, _Tally:648, workload:679

- `backend/app/change_requests/__init__.py` (0 lines)

- `backend/app/change_requests/models.py` (213 lines): ChangeRequestSize:28, ChangeRequestStatus:38, ChangeRequest:60, ChangeRequestComment:173, ChangeRequestAttachment:194

- `backend/app/change_requests/router.py` (246 lines): list_all_change_requests:42, list_change_requests:81, create_change_request:98, get_change_request:113, update_change_request:122, start_review:139, send_to_client:154, decide_change_request:170, list_comments:190, add_comment:200, list_attachments:214, upload_attachment:223, download_attachment:237

- `backend/app/change_requests/schemas.py` (269 lines): _title:15, _description:19, _long:26, _date:30, ChangeRequestCreate:34, ChangeRequestVersion:59, ChangeRequestUpdate:65, ChangeRequestDecision:122, MilestoneBrief:132, ChangeRequestOut:139, ChangeRequestListOut:186, _comment_body:198, CommentCreate:205, ClientCommentCreate:217, CommentOut:227, AttachmentOut:236, ProjectRef:248, PortfolioChangeRequestOut:254, PortfolioChangeRequestListOut:258

- `backend/app/change_requests/service.py` (860 lines): _not_found:57, _version_conflict:61, _closed:67, _waiting_for_client:73, _invalid:96, _text:105, _commit:109, requests_out:120, _milestones_with_started_work:206, list_requests:231, list_all:259, get_request:305, awaiting_client_by_project:314, lock_project:334, _lock_request:345, _check_milestone:362, _next_code:376, create_request:385, update_request:413, start_review:470, _check_assessed:499, _locked_milestone:537, send_to_client:548, client_decide:604, decide:640, _close:664, _person:729, comments_out:733, add_comment:762, attachments_out:785, add_attachment:807, get_attachment:842, file_response:851

- `backend/app/client/__init__.py` (0 lines)

- `backend/app/client/pdf.py` (58 lines): _ReportPdf:11, build_report_pdf:19

- `backend/app/client/router.py` (237 lines): get_portal:43, get_project:51, get_roadmap:60, list_change_requests:70, submit_change_request:83, get_change_request:94, get_report:102, download_report:114, decide_change_request:132, list_change_request_comments:149, add_change_request_comment:158, list_change_request_attachments:170, upload_change_request_attachment:178, download_change_request_attachment:191, list_requirements:203, get_requirement:215, respond_to_requirement:226

- `backend/app/client/schemas.py` (311 lines): ClientOrganisationOut:23, PublishedBy:28, LatestUpdate:33, ClientMilestoneOut:39, NextMilestone:64, ClientPersonOut:72, ClientProjectOut:77, ClientContactOut:116, ClientReportBrief:123, ClientReportOut:133, ClientUpdateOut:142, ClientChangeRequestBrief:162, ClientMilestoneRef:169, ClientChangeRequestOut:174, ClientChangeRequestListOut:206, ProgressPointOut:214, ClientProjectDetailOut:219, ClientKpis:231, ClientLatestReport:243, ClientUpcomingMilestone:248, ClientPhaseOut:253, ClientRoadmapOut:266, ClientPortalOut:281, ClientCommentOut:295, ClientAttachmentOut:305

- `backend/app/client/service.py` (785 lines): _not_found:82, _visible:87, _published:100, _title:106, _role_label:110, _people:114, _published_reports:120, _visible_milestones:136, _client_milestone:144, _leads:163, _report_event:183, _events:197, _brief:256, _projects_out:269, portal:344, get_project:402, contacts:409, project_detail:465, project_roadmap:492, roadmap_of:501, get_report:538, report_document:553, _requests_out:575, list_change_requests:629, get_change_request:637, submit_change_request:645, decide_change_request:655, _client_comment:674, _client_attachment:684, _request_of:695, list_comments:702, add_comment:710, list_attachments:719, add_attachment:728, download_attachment:740, list_requirements:756, get_requirement:766, respond_to_requirement:774

- `backend/app/common/__init__.py` (0 lines)

- `backend/app/common/borek_pdf.py` (350 lines): clean:55, cut:60, BorekPdf:65

- `backend/app/common/enums.py` (159 lines): GlobalRole:6, DataCenterRole:38, OrganisationType:47, ProjectType:52, RagStatus:59, ReportState:65, StakeholderInfluence:70, FinanceEntryKind:76, ProjectStatus:81, ProjectRole:90, MembershipSource:95, StatusCategory:100, BlockedCategory:110, AttachmentKind:120, TaskPriority:125, RaciRole:133, ImpactUnit:142, EstimateUnit:150, sql_in:156

- `backend/app/common/validation.py` (109 lines): has_control_chars:22, clean_text:32, clean_optional_text:42, clean_phone:64, clean_email:90, check_date:101, like_escape:107

- `backend/app/core/__init__.py` (0 lines)

- `backend/app/core/ai.py` (184 lines): AiFailure:33, AiError:41, AiRequest:48, AiAnswer:54, _post:60, _openai:85, _anthropic:111, _http_client:139, deliver:143, complete:149

- `backend/app/core/config.py` (254 lines): Settings:11, _is_uuid:244, get_settings:253

- `backend/app/core/database.py` (83 lines): Base:31, IdMixin:35, TimestampMixin:43, create_engine:54, get_engine:68, get_sessionmaker:73, get_session:77

- `backend/app/core/errors.py` (163 lines): AppError:34, error_response:53, too_large_response:68, _app_error_handler:75, _http_error_handler:85, _field_name:98, _validation_error_handler:107, _db_error_summary:117, _integrity_error_handler:125, _data_error_handler:135, _unhandled_error_handler:143, register_error_handlers:157

- `backend/app/core/logging.py` (29 lines): JsonFormatter:10, configure_logging:24

- `backend/app/core/mail.py` (114 lines): Email:31, MailError:38, _graph_token:46, _send_graph:69, _send_log:90, deliver:99, send:107

- `backend/app/core/middleware.py` (176 lines): get_request_id:21, RequestIdMiddleware:25, NoStoreMiddleware:55, _too_large:83, BodySizeLimitMiddleware:87, SecurityHeadersMiddleware:154

- `backend/app/core/model_registry.py` (24 lines)

- `backend/app/core/storage.py` (49 lines): _root:19, path_for:23, discard:27, new_file:34

- `backend/app/dashboard/__init__.py` (0 lines)

- `backend/app/dashboard/router.py` (37 lines): pm_dashboard:19, my_dashboard:28

- `backend/app/dashboard/schemas.py` (74 lines): MemberCounts:13, ProjectCard:19, AttentionList:32, StatusCategoryCount:39, PmDashboard:44, MyDashboard:60

- `backend/app/dashboard/service.py` (218 lines): _total:29, _card:39, _attention:54, _status_breakdown:79, pm_dashboard:98, my_dashboard:120, _member_counts:186

- `backend/app/data_center/__init__.py` (0 lines)

- `backend/app/data_center/access.py` (106 lines): DataCenterAccess:33, resolve_access:50, with_access:94

- `backend/app/data_center/documents.py` (179 lines): _out:30, _audit:44, _get:56, list_documents:63, add_document:107, save_file:123, download_document:148, remove_document:167

- `backend/app/data_center/messages.py` (221 lines): _attached:36, _out:61, list_messages:73, _invalid:107, _attachable:116, _already_sent:141, post_message:152

- `backend/app/data_center/models.py` (93 lines): ProjectDocument:29, ProjectMessage:52, ProjectMessageAttachment:71

- `backend/app/data_center/router.py` (151 lines): _staff_only:31, _clients_only:36, list_documents:59, upload_document:78, download_document:88, remove_document:97, list_messages:106, post_message:123

- `backend/app/data_center/schemas.py` (64 lines): PersonOut:13, DocumentOut:21, DocumentListOut:31, clean_message:39, MessageAttachmentOut:45, MessageOut:53, MessageListOut:61

- `backend/app/finance/__init__.py` (0 lines)

- `backend/app/finance/models.py` (63 lines): ProjectBudget:23, FinanceEntry:43

- `backend/app/finance/router.py` (74 lines): get_finance:26, set_budget:33, list_entries:41, add_entry:59, archive_entry:69

- `backend/app/finance/schemas.py` (84 lines): BudgetSet:18, FinanceEntryCreate:34, FinanceOut:55, FinanceEntryOut:69, FinanceEntryListOut:80

- `backend/app/finance/service.py` (186 lines): _version_conflict:23, _build:29, summaries:44, get_finance:74, set_budget:79, list_entries:122, add_entry:137, archive_entry:170

- `backend/app/health/__init__.py` (0 lines)

- `backend/app/health/router.py` (42 lines): HealthResponse:18, ReadyResponse:23, health:29, ready:35

- `backend/app/main.py` (71 lines): _upload_limit_bytes:22, create_app:29

- `backend/app/manager/__init__.py` (0 lines)

- `backend/app/manager/next_action.py` (118 lines): NextActionKind:26, NextAction:33, next_actions:42

- `backend/app/manager/router.py` (36 lines): dashboard:22, project_overview:30

- `backend/app/manager/schemas.py` (96 lines): NextMilestone:10, PublishedProgress:20, ProjectRef:29, DeliveryEvent:35, UpcomingMilestone:51, ManagerKpis:55, ManagerDashboardOut:66, MilestoneCompletion:73, TrendPoint:78, ProjectOverviewOut:84

- `backend/app/manager/service.py` (326 lines): scope:40, _ref:48, _published:52, published_progress:56, _next:91, _open_milestones:95, next_milestones:105, _events:114, _awaiting_client:226, dashboard:241, _days_left:291, project_overview:295

- `backend/app/milestones/__init__.py` (0 lines)

- `backend/app/milestones/models.py` (114 lines): ProjectPhase:29, Milestone:58

- `backend/app/milestones/router.py` (172 lines): get_roadmap:33, list_phases:44, create_phase:54, reorder_phases:69, get_phase:78, update_phase:87, archive_phase:100, list_milestones:113, create_milestone:128, get_milestone:143, update_milestone:153, archive_milestone:167

- `backend/app/milestones/schemas.py` (275 lines): PhaseStatus:14, MilestoneState:22, _name:34, _long:38, _date:42, _not_null:46, PhaseCreate:55, PhaseUpdate:77, PhaseOrder:103, PhaseOut:111, MilestoneCreate:137, MilestoneUpdate:159, MilestoneOut:193, LinkedTaskOut:236, MilestoneDetailOut:246, RoadmapPhaseOut:253, RoadmapOut:257

- `backend/app/milestones/service.py` (878 lines): today:44, _invalid:48, _version_conflict:57, _phase_not_found:61, _milestone_not_found:65, _people:69, _commit:76, TaskCounts:91, _task_counts:97, DateChange:117, _date_changes:122, milestone_state:153, milestone_progress:169, milestones_out:175, phase_out:235, active_phases:282, active_milestones:291, get_phase:303, get_milestone:312, Roadmap:322, build_roadmap:328, ProgressPoint:354, overall_progress:359, progress_with_tasks:367, task_totals:379, _project_task_dates:398, project_progress:416, progress_trend:425, date_range:474, _roadmap_dates:480, roadmap_out:487, phase_out_of:505, milestone_detail:514, create_phase:547, update_phase:583, reorder_phases:614, archive_phase:629, _check_owner:671, check_milestone:685, _check_phase:702, _next_code:708, create_milestone:717, update_milestone:756, sync_completion:807, archive_milestone:857

- `backend/app/notifications/__init__.py` (0 lines)

- `backend/app/notifications/events.py` (636 lines): _as:68, _project:72, members_added:81, _task_params:105, _task:109, _involved:129, task_created:140, task_changed:147, task_commented:185, task_mentioned:211, task_attachment_added:224, _team:233, _reviewers:237, _change_request:251, change_request_submitted:271, _followers:293, change_request_review_started:304, change_request_sent_to_client:316, change_request_decided:330, change_request_commented:352, report_published:376, _milestone_params:394, _oversight:405, milestone_changed:410, milestones_running_late:450, requirement_published:495, requirement_answered:511, attention_item_added:537, blocker_raised:557, _other_roles:584, project_document_added:601, project_message_posted:617

- `backend/app/notifications/models.py` (61 lines): Notification:12, NotificationSetting:47

- `backend/app/notifications/router.py` (75 lines): list_notifications:28, unread_count:46, read_all:52, read_one:57, get_settings:64, update_settings:70

- `backend/app/notifications/schemas.py` (64 lines): NotificationProject:8, NotificationActor:14, NotificationOut:19, NotificationListOut:36, UnreadCountOut:42, ReadAllOut:46, SettingOut:50, SettingsOut:55, SettingsUpdate:59

- `backend/app/notifications/service.py` (395 lines): settings_for:72, notify:94, project_leads:142, managers:153, account_managers:160, client_contacts:173, _visible:195, _data_center_still_open:216, _mine:234, _encode:238, _decode:243, unread_count:257, list_notifications:266, mark_read:323, mark_all_read:335, get_settings:348, update_settings:354, delete_old:390

- `backend/app/organisations/__init__.py` (0 lines)

- `backend/app/organisations/members.py` (241 lines): _status:36, to_out:44, _not_a_member:63, _client_organisation:67, _member:83, list_members:90, add_member:107, insert_member:121, renew_invite:153, remove_member:166, refuse_last_contact:193, create_organisation:209

- `backend/app/organisations/models.py` (66 lines): Organisation:21, OrganisationAccountManager:50

- `backend/app/organisations/router.py` (236 lines): _with_invite:41, list_organisations:60, create_organisation:87, get_organisation:112, update_organisation:121, archive_organisation:130, set_account_managers:139, set_project_contacts:148, list_members:167, add_member:187, renew_member_invite:210, remove_member:230

- `backend/app/organisations/schemas.py` (233 lines): OrganisationBrief:17, PersonBrief:22, _clean_name:28, clean_job_title:32, _clean_industry:37, _clean_website:41, _clean_optional_email:55, _OrganisationDetails:61, OrganisationCreate:76, OrganisationUpdate:96, OrganisationProject:114, OrganisationOut:124, OrganisationListOut:142, AccountManagersUpdate:149, OrganisationMemberCreate:160, OrganisationMemberOut:176, OrganisationMemberListOut:193, MemberInviteOut:200, OrganisationMemberCreatedOut:213, OrganisationCreatedOut:218, ProjectContactsUpdate:225

- `backend/app/organisations/service.py` (538 lines): _not_found:32, _duplicate_name:36, _version_conflict:40, get_organisation:48, _name_taken:55, account_managers:64, _brief:81, _projects:85, to_out:132, _check_project_manager:173, list_organisations:198, insert_organisation:225, _plain:260, update_organisation:264, archive_organisation:324, set_account_managers:353, _replace_account_managers:371, set_project_contacts:436, projects_left_without_contact:514

- `backend/app/picklists/__init__.py` (0 lines)

- `backend/app/picklists/models.py` (43 lines): PicklistKey:14, PicklistValue:24

- `backend/app/picklists/router.py` (52 lines): list_picklists:25, add_value:34, update_value:43

- `backend/app/picklists/schemas.py` (54 lines): _value:9, PicklistValueIn:13, PicklistValueUpdate:21, PicklistValueOut:42, PicklistOut:50

- `backend/app/picklists/service.py` (196 lines): check_key:53, _out:66, list_picklists:72, active_values:101, _duplicate:111, _check_unique:115, _stale:127, add_value:131, update_value:160

- `backend/app/portfolio/__init__.py` (0 lines)

- `backend/app/portfolio/access_pdf.py` (96 lines): person_row:32, _AccessPdf:46, build_access_pdf:54

- `backend/app/portfolio/router.py` (141 lines): portfolio:32, access_overview:63, export_access_overview:101

- `backend/app/portfolio/schemas.py` (83 lines): PortfolioProject:18, PortfolioOut:50, AccessProject:62, AccessPerson:70, AccessOverviewOut:79

- `backend/app/portfolio/service.py` (371 lines): _order_by:47, _leads_and_counts:54, portfolio:74, _access_conditions:205, _access_rows:247, access_overview:313, access_csv:344

- `backend/app/portfolio_health/__init__.py` (0 lines)

- `backend/app/portfolio_health/models.py` (87 lines): ClientStatus:23, BlockerStatus:30, _in:37, ProjectStatusBoard:41

- `backend/app/portfolio_health/overview.py` (485 lines): assess:82, _members:140, _count_by_project:159, _people:170, _next_milestone:179, _current_phase:188, portfolio_health:205, blocked_tasks:408

- `backend/app/portfolio_health/pdf.py` (555 lines): _label:54, _day:58, _plural:62, reason_text:66, _progress:88, _stamp:94, _Pdf:100, _Writer:112, build_overview_pdf:230, overview_pdf:490

- `backend/app/portfolio_health/report.py` (230 lines): _impact:51, _people:58, _risks:62, project_health_report:110, _task_totals:228

- `backend/app/portfolio_health/report_pdf.py` (67 lines): _day:12, draw_sections:16, build_report_pdf:46

- `backend/app/portfolio_health/report_schemas.py` (173 lines): Rag:23, ReportOverall:29, ReportSchedule:39, ReportChangeRequest:49, ReportScope:58, ReportDelivery:66, RiskKind:76, ReportRiskItem:82, ReportRisks:91, ReportAttentionItem:98, ReportClient:105, ProjectHealthReportOut:120, SectionFact:147, SectionTable:155, ReportSection:160

- `backend/app/portfolio_health/report_sections.py` (139 lines): _day:19, _pct:23, _words:27, sections:32

- `backend/app/portfolio_health/roadmap.py` (226 lines): add_months:37, window:43, marker:54, actual_progress:62, planned_progress:70, timeline:81, visible_projects:93, load_plans:115, client_briefs:136, portfolio_roadmap:148

- `backend/app/portfolio_health/router.py` (236 lines): _can_edit:46, get_client_status:52, get_health_report:63, get_health_report_pdf:86, put_client_status:104, get_team_blocker:116, patch_team_blocker:127, portfolio_roadmap:139, portfolio_health:171, portfolio_blocked_tasks:186, portfolio_health_pdf:221

- `backend/app/portfolio_health/schemas.py` (335 lines): PartStamp:24, ClientStatusOut:34, ClientStatusUpdate:42, BoardMember:57, TeamBlockerOut:64, TeamBlockerUpdate:74, MilestoneMarker:98, LanePhase:106, LaneMilestone:121, RoadmapLane:132, PortfolioRoadmapOut:164, HealthLevel:174, HealthReasonCode:182, HealthReason:199, ProjectHealth:209, HealthTasks:214, HealthMilestone:220, HealthPhase:228, HealthClient:237, HealthTeam:245, ProjectHealthRow:255, HealthSummary:286, PortfolioHealthOut:300, ProjectBrief:309, BlockedTaskRow:315, BlockedTasksOut:328

- `backend/app/portfolio_health/service.py` (177 lines): _conflict:44, is_stale:50, has_client:56, _board:62, _person:66, _value:73, _stamp:77, client_status_out:86, team_members:100, team_blocker_out:113, save_part:130

- `backend/app/preprojects/__init__.py` (0 lines)

- `backend/app/preprojects/access.py` (88 lines): forbidden:31, can_open_tab:35, scope:39, can_view:52, can_edit:62, can_assign:69, can_create_project:74, require_view:81, require_edit:86

- `backend/app/preprojects/documents.py` (119 lines): _record:28, _out:35, list_documents:59, upload_document:80, get_for_download:105

- `backend/app/preprojects/extract.py` (141 lines): _dates:42, _name:52, lines_of_pdf:62, lines_of_docx:72, lines_of:95, parse:107

- `backend/app/preprojects/models.py` (155 lines): OfferStatus:37, OfferSource:44, PreProject:49, ProjectOffer:84, ProjectOfferVersion:111, PreProjectDocument:138

- `backend/app/preprojects/offer_pdf.py` (50 lines): build_offer_pdf:11, _day:49

- `backend/app/preprojects/project_access.py` (66 lines): get_project:30, can_view:37, can_upload:48, require_view:59, require_upload:64

- `backend/app/preprojects/router.py` (289 lines): _require_tab:50, list_pre_projects:56, pre_project_options:80, create_pre_project:87, get_pre_project:95, update_pre_project:104, list_documents:116, upload_document:124, download_document:135, get_offer:155, save_offer:161, upload_offer:169, change_offer_status:182, project_preview:190, create_project:199, download_version:211, export_version_pdf:242, get_project_offer:272, upload_project_offer:281

- `backend/app/preprojects/schemas.py` (342 lines): _opt:16, PreProjectCreate:26, PreProjectUpdate:63, PreProjectBrief:101, PreProjectOut:117, PreProjectListOut:130, PreProjectOptions:138, OfferPhase:151, OfferMilestone:176, OfferForm:206, OfferSave:240, OfferStatusChange:251, OfferVersionOut:258, OfferOut:269, OfferState:286, ProjectFromOffer:293, ProjectFromOfferOut:321, DocumentOut:331, DocumentList:340

- `backend/app/preprojects/service.py` (996 lines): not_found:83, _offer_not_found:87, _conflict:91, _invalid:97, _person:106, _plain:110, _commit:117, picklist:128, _check_value:142, _people_with_role:153, options:162, _check_person:172, _users:183, _offer_statuses:193, _briefs:206, list_records:235, get_record:274, _out:281, view_record:300, _next_code:314, create_record:319, _notify_assignment:373, update_record:398, _offer_of:484, _versions:497, _has_plan:507, offer_out:511, _state:553, view_offer:571, _writable_offer:588, _add_version:623, save_offer:653, _store_offer_file:677, _check_file_type:693, upload_to_record:698, project_offer:726, upload_to_project:750, change_status:777, get_version:807, authorize_offer:835, _accepted_offer:859, project_preview:870, create_project_from_offer:896

- `backend/app/project_reports/__init__.py` (0 lines)

- `backend/app/project_reports/ai_context.py` (461 lines): ProjectFacts:64, _dump:77, _cut:81, _day:86, _item:92, _part:97, _within:101, build_facts:106, _plan:145, _tasks:222, _change_requests:286, _request:319, _requirements:338, _status_reports:382, _registers:408, _fit:451

- `backend/app/project_reports/ai_writer.py` (239 lines): _Section:62, _Answer:67, _app_error:103, GenerationGate:110, AiRuntime:151, _plain:167, _check_references:178, _read:186, write:208

- `backend/app/project_reports/content.py` (530 lines): default_title:56, _start:66, _after:70, _iso:75, _percent:79, _cut:83, impact_text:87, _filter_facts:97, tasks_content:148, _milestone_group:245, milestone_in_period:274, _milestone_row:285, milestone_kpis:304, milestones_content:320, _decision:381, change_requests_content:389, project_status_content:485, build:512

- `backend/app/project_reports/models.py` (101 lines): ReportKind:32, PeriodKind:40, Audience:46, ProjectReport:52

- `backend/app/project_reports/pdf.py` (118 lines): _day:15, _widths:34, build_pdf:48

- `backend/app/project_reports/router.py` (296 lines): _ai_runtime:55, _project:66, _pdf_response:84, list_reports:129, generate_report:164, get_report:179, edit_report:188, share_report:207, download_report:225, archive_report:238, client_list:251, client_generate:265, client_get:279, client_pdf:289

- `backend/app/project_reports/schemas.py` (320 lines): Kpi:22, DistributionItem:28, Fact:34, Table:40, ReportContent:48, MilestoneFilter:65, ReportFilters:71, ReportLanguage:101, _title:106, ReportSettings:110, ReportEdit:225, ReportShare:229, ReportBrief:242, ReportAi:260, ReportOut:272, ReportListOut:284, ClientReportBrief:292, ClientReportDetail:305, ClientReportListOut:317

- `backend/app/project_reports/service.py` (687 lines): not_found:65, _conflict:69, _sees_all:75, _readable_by:79, _not_a_clients_draft:86, list_reports:94, get_report:126, _apply:147, _ai_info:193, _written_by_ai:198, generate:240, _request_key:251, _same_request:256, _create:272, edit:301, _audited:341, _require_client_portal:348, _commit:357, share:365, archive:426, _people:446, _brief:452, briefs:456, client_name:483, report_out:490, _period:504, period_text:510, _client_section:521, _milestone_code:540, _client_milestones:544, client_view:576, _readable_by_client:601, generate_for_client:609, client_reports:627, client_report:656

- `backend/app/projects/__init__.py` (0 lines)

- `backend/app/projects/invitations.py` (262 lines): ProjectInviteIn:45, ProjectInviteOut:79, _invalid:88, _not_listed:97, _client_organisation:101, _email_taken:118, invite:128, _listed:190, _already_joined:215, resend:219, revoke:230, remove:251

- `backend/app/projects/membership.py` (242 lines): ProjectAccess:25, assigned_clients:55, internal_project_ids:62, oversight_project_ids:69, overview_project_ids:80, visible_project_ids:109, project_access:128, _membership_access:149, lead_rights_in:189, Membership:199, list_memberships:206, is_member:217, project_role:230

- `backend/app/projects/models.py` (126 lines): Project:30, ProjectMember:85, ProjectClientContact:111

- `backend/app/projects/people.py` (156 lines): Person:30, TeamMember:41, AccountManager:46, ClientContact:50, PeopleActions:54, ProjectPeopleOut:65, _person:74, project_people:85

- `backend/app/projects/router.py` (407 lines): _invite_out:48, _project_out:75, _member_out:102, _detail:112, _require_view:122, create_project:131, list_categories:159, _change_requests_visible:171, list_projects:196, get_project:247, update_project:255, archive_project:267, _require_manage:273, project_people:283, invite_person:294, resend_invite:319, revoke_invite:343, remove_person:355, list_members:367, add_member:375, change_member_role:385, remove_member:401

- `backend/app/projects/schemas.py` (248 lines): _clean_description:25, _check_start:29, _check_end:33, _clean_category:40, NewClientIn:44, MemberIn:60, MemberRoleUpdate:67, MemberOut:73, TaskSummary:81, ProjectCreate:97, ProjectUpdate:157, ProjectOut:190, ProjectDetailOut:221, ClientContactCreatedOut:225, ProjectCreatedOut:230, CategoryOut:239, ProjectListOut:244

- `backend/app/projects/service.py` (801 lines): _text:60, not_found:64, version_conflict:68, client_organisations:74, _check_client_organisation:87, get_project:108, get_active_project:115, ensure_writable:122, get_writable_project:135, authorize:141, allowed_in:159, _load_members:164, list_members:176, summary_columns:182, make_summary:200, task_summaries:213, latest_health:235, list_projects:260, _check_member_users:315, _refuse_account_manager_leads:349, _duplicate_code:370, NewContact:380, create_project:388, _check_no_shared_content:479, _check_no_waiting_request:500, update_project:518, archive_project:622, add_member:635, _get_member:678, _ensure_another_lead:691, change_member_role:719, remove_member:749, list_categories:780

- `backend/app/registers/__init__.py` (0 lines)

- `backend/app/registers/models.py` (128 lines): RegisterKind:27, Level:33, RiskStatus:41, IssueStatus:47, DecisionStatus:54, _in:68, RegisterItem:72

- `backend/app/registers/router.py` (127 lines): _add_routes:28

- `backend/app/registers/schemas.py` (117 lines): _long:21, _short:25, _date:29, RegisterFields:33, RegisterCreate:61, RegisterUpdate:70, RegisterItemOut:89, RegisterListOut:114

- `backend/app/registers/service.py` (257 lines): _invalid:33, _not_found:42, _check_owner:46, _check_fields:60, _plain:71, items_out:75, list_items:113, get_item:137, _next_code:151, create_item:161, _commit:196, update_item:206, archive_item:239

- `backend/app/reporting/__init__.py` (0 lines)

- `backend/app/reporting/models.py` (89 lines): StatusReport:22, Stakeholder:59

- `backend/app/reporting/router.py` (202 lines): _one:33, _sees_drafts:37, list_status_reports:46, create_status_report:78, get_status_report:93, download_status_report:111, update_status_report:127, publish_status_report:141, archive_status_report:151, list_stakeholders:163, create_stakeholder:176, update_stakeholder:185, archive_stakeholder:198

- `backend/app/reporting/schemas.py` (196 lines): _long_text:20, _short_text:24, _summary:28, _report_date:35, StatusReportCreate:39, StatusReportUpdate:60, StatusReportOut:90, StatusReportListOut:109, StakeholderFields:116, StakeholderCreate:155, StakeholderUpdate:164, StakeholderOut:182

- `backend/app/reporting/service.py` (364 lines): _version_conflict:28, _report_not_found:35, _people:39, reports_out:46, list_reports:72, get_report:121, _ensure_draft:132, create_report:139, update_report:169, publish_report:200, archive_report:228, latest_published:246, _stakeholder_not_found:266, _get_stakeholder:270, list_stakeholders:283, create_stakeholder:292, update_stakeholder:319, archive_stakeholder:350

- `backend/app/requirements/__init__.py` (0 lines)

- `backend/app/requirements/models.py` (119 lines): RequirementStatus:25, AcceptanceDecision:36, Requirement:47, RequirementVersion:86

- `backend/app/requirements/router.py` (107 lines): list_requirements:29, create_requirement:45, get_requirement:60, update_requirement:69, publish_requirement:84, archive_requirement:101

- `backend/app/requirements/schemas.py` (242 lines): _title:20, _description:24, _long:31, _criteria:35, RequirementCreate:56, RequirementUpdate:80, RequirementVersionRef:121, MilestoneBrief:127, RequirementVersionOut:134, RequirementOut:150, RequirementListOut:172, ClientRequirementResponse:183, ClientRequirementVersionOut:202, ClientMilestoneLink:216, ClientRequirementOut:221, ClientRequirementListOut:237

- `backend/app/requirements/service.py` (608 lines): _not_found:52, _version_conflict:56, _closed:60, _invalid:68, _commit:77, _touch:85, _versions:93, _newest_published:109, _state:113, _people:121, _milestones:127, requirements_out:136, _counts:206, list_requirements:211, get_requirement:228, _check_owner:240, _next_code:254, create_requirement:263, update_requirement:303, publish:372, archive:423, client_requirements:448, client_counts:463, client_requirement:467, _client_state:476, awaiting_answer_by_project:484, client_out:502, respond:561

- `backend/app/sprints/__init__.py` (0 lines)

- `backend/app/sprints/models.py` (108 lines): SprintState:28, TaskOutcome:34, Sprint:39, SprintTaskOutcome:90

- `backend/app/sprints/router.py` (145 lines): list_sprints:37, create_sprint:60, move_tasks:75, get_sprint:85, update_sprint:96, start_sprint:110, complete_sprint:124, archive_sprint:139

- `backend/app/sprints/schemas.py` (194 lines): _name:15, _goal:19, _date:23, _check_order:27, SprintCreate:32, SprintUpdate:52, SprintStart:76, SprintComplete:95, MoveTasks:113, SprintBrief:123, SprintCounts:130, SprintReport:138, SprintOut:147, SprintListOut:168, SprintTaskOut:175, SprintDetailOut:189, MoveTasksOut:193

- `backend/app/sprints/service.py` (638 lines): today:50, _invalid:54, _not_found:63, _version_conflict:67, _completed:71, _commit:75, _brief:83, get_sprint:92, check_sprint:99, sprint_names:114, list_sprints:122, _people:151, sprints_out:161, _times_spilled:240, _person:254, sprint_detail:258, _new_sprint:326, create_sprint:360, update_sprint:369, start_sprint:408, complete_sprint:477, archive_sprint:553, move_tasks:583, open_sprint_ids:636

- `backend/app/task_links/__init__.py` (0 lines)

- `backend/app/task_links/models.py` (41 lines): LinkType:15, TaskLink:22

- `backend/app/task_links/router.py` (47 lines): list_links:24, add_link:34, remove_link:43

- `backend/app/task_links/schemas.py` (75 lines): LinkKind:11, kind_of:44, LinkIn:51, LinkedTask:61, TaskLinkOut:69

- `backend/app/task_links/service.py` (146 lines): _brief:21, _invalid:25, list_links:34, _history:80, add_link:95, remove_link:137

- `backend/app/tasks/__init__.py` (0 lines)

- `backend/app/tasks/activity.py` (60 lines): _readable:14, snapshot:22, diff:46, record:50

- `backend/app/tasks/csv_import.py` (654 lines): ImportFileError:122, Issue:127, ParsedComment:137, ParsedAttachment:144, ImportRow:150, ParsedFile:175, decode_text:190, detect_separator:205, _norm:213, read_table:217, _Row:241, clean_line:272, clean_block:280, replace_mentions:287, parse_datetime:292, _day:325, estimate_from_seconds:336, _estimate:356, _priority:386, _blocked_category:397, _labels:408, _parse_comment:431, _parse_attachment:443, _collect_names:456, _description:466, _build_row:485, _xlsx_text:562, read_xlsx:577, parse_file:621

- `backend/app/tasks/details.py` (410 lines): _brief:39, _forbidden:43, list_activity:50, _comment_out:83, _mentioned_by_comment:95, list_comments:111, _get_comment:127, _mentionable:136, add_comment:172, edit_comment:186, archive_comment:215, _attachment_out:233, list_attachments:251, get_attachment:263, add_link:272, content_type_for:325, _clean_file_name:330, store_upload:340, add_file:374, archive_attachment:394

- `backend/app/tasks/details_router.py` (149 lines): list_activity:35, list_comments:52, add_comment:60, edit_comment:68, delete_comment:81, list_attachments:94, upload_file:102, add_link:114, download_file:123, delete_attachment:143

- `backend/app/tasks/details_schemas.py` (116 lines): _clean_body:14, _unique_ids:21, CommentIn:25, CommentEditIn:39, CommentOut:54, LinkIn:64, AttachmentOut:89, ActivityOut:102, ActivityListOut:112

- `backend/app/tasks/importer.py` (377 lines): normalize_name:67, UserIndex:72, StatusIndex:99, _Plan:131, _order_key:138, _comment_body:144, _out:154, import_tasks:160, _save:281

- `backend/app/tasks/labels.py` (38 lines): list_labels:19

- `backend/app/tasks/models.py` (220 lines): WorkflowStatus:33, Task:52, TaskComment:153, TaskCommentMention:166, TaskAttachment:181, TaskActivity:205

- `backend/app/tasks/pdf_export.py` (108 lines): printable:25, _estimate:29, task_row:36, _TaskListPdf:50, build_pdf:58

- `backend/app/tasks/router.py` (609 lines): _project_for:58, _task_for:79, _cross_project_scope:100, _limit_archived_to_leads:109, task_filters:116, list_statuses:184, create_status:192, reorder_statuses:201, update_status:210, delete_status:223, create_task:241, _read_csv_upload:255, import_project_tasks:269, list_project_tasks:295, project_task_stats:319, list_project_labels:330, list_tasks:350, _filter_summary:379, _export_response:419, export_project_tasks:462, export_tasks:486, my_tasks:514, get_task:541, update_task:547, report_blocker:565, assign_task:595, archive_task:604

- `backend/app/tasks/schemas.py` (457 lines): _clean_name:35, StatusCreate:39, StatusUpdate:48, StatusOrder:62, StatusBrief:68, LabelOut:74, StatusOut:79, _clean_labels:93, _clean_title:112, _clean_description:116, _clean_reason:120, estimate_too_large:124, _check_estimate:134, _check_start:142, _check_due:146, TaskCreate:150, TaskUpdate:202, AssigneeUpdate:270, UserBrief:279, MilestoneBrief:285, TaskOut:292, TaskListOut:332, BoardColumn:339, BoardOut:345, ImportIssueOut:352, ImportResultOut:359, ReportBlocker:394, StatusCount:413, PriorityCount:419, TaskStatsOut:424

- `backend/app/tasks/service.py` (737 lines): not_found:77, version_conflict:81, _invalid:87, _select_rows:99, _brief:112, _to_out:116, get_task_out:170, get_task:177, TaskFilters:184, _order_by:291, scope_for_member:301, _list_conditions:306, list_tasks:321, focus_tasks:362, export_tasks:398, board:419, _check_assignee:443, apply_status:464, create_task:494, default_status:562, _user_name:585, update_task:591, assign_task:697, archive_task:730

- `backend/app/tasks/stats.py` (97 lines): task_stats:26

- `backend/app/tasks/statuses.py` (358 lines): _status_not_found:33, _duplicate_name:37, _last_done:46, create_defaults:54, get_status:65, project_statuses:78, list_statuses:87, status_out:113, _done_count:122, _retarget_tasks:134, _ensure_name_free:196, create_status:209, update_status:231, reorder_statuses:284, delete_status:307

- `backend/app/tasks/transfer.py` (109 lines): protect_cell:47, unprotect_cell:52, build_table:57, build_csv:85, build_xlsx:93

- `backend/app/users/__init__.py` (0 lines)

- `backend/app/users/models.py` (79 lines): User:23, UserInvite:59

- `backend/app/users/router.py` (88 lines): list_users:22, _profile:59, get_profile:77, update_profile:83

- `backend/app/users/schemas.py` (53 lines): UserListItem:9, UserListOut:18, ProfileOut:25, ProfileUpdate:35

- `frontend/src/app/App.tsx` (24 lines): App:12

- `frontend/src/app/guards.tsx` (63 lines): RequireAuth:9, StaffOnly:20, RedirectIfAuthed:29, RequireRole:36, RequirePermission:46, RoleHome:54, ByRole:60

- `frontend/src/app/router.tsx` (346 lines): TaskListRedirect:74

- `frontend/src/app/routes.ts` (158 lines)

- `frontend/src/app/staffPaths.ts` (32 lines): useStaffPaths:8

- `frontend/src/features/accountManager/AccountManagerLayout.tsx` (104 lines): titleFor:18, Toast:40, AccountManagerLayout:60

- `frontend/src/features/accountManager/am.css` (282 lines)

- `frontend/src/features/accountManager/AmBoardPages.tsx` (193 lines): useWorkFilter:23, useOpenTasks:51, AmBacklogPage:68, ReadOnlyBoard:128, AmChangeRequestsPage:170

- `frontend/src/features/accountManager/AmHomePage.tsx` (136 lines): AmHomePage:17

- `frontend/src/features/accountManager/AmOfferPage.tsx` (32 lines): AmOfferPage:7

- `frontend/src/features/accountManager/AmOverviewPage.tsx` (129 lines): AmOverviewPage:16

- `frontend/src/features/accountManager/AmProjectActions.tsx` (39 lines): AmProjectActions:10

- `frontend/src/features/accountManager/AmProjectLayout.tsx` (94 lines): Switcher:14, AmProjectLayout:47

- `frontend/src/features/accountManager/AmProjectsPage.tsx` (62 lines): AmProjectsPage:13

- `frontend/src/features/accountManager/AmReportsPage.tsx` (102 lines): AmReportsPage:30

- `frontend/src/features/accountManager/AmSettingsPages.tsx` (177 lines): Settings:20, AmProfilePage:52, AmSecurityPage:100, AmNotificationsPage:108, AmPreferencesPage:150

- `frontend/src/features/accountManager/AmTasksPage.tsx` (124 lines): AmTasksPage:16

- `frontend/src/features/accountManager/amUi.ts` (14 lines)

- `frontend/src/features/accountManager/amWork.css` (51 lines)

- `frontend/src/features/accountManager/amWork.ts` (60 lines)

- `frontend/src/features/accountManager/AmWorkParts.tsx` (31 lines): PriorityMark:5, Person:17

- `frontend/src/features/accountManager/StakeholdersPage.tsx` (52 lines): StakeholdersPage:13

- `frontend/src/features/admin/accessApi.ts` (203 lines): useSetRolePermission:42, useResetRole:52, useAccessMutation:121, filterParams:170, downloadAccessExport:190

- `frontend/src/features/admin/admin.css` (239 lines)

- `frontend/src/features/admin/AdminAccessPages.tsx` (435 lines): useProjectTones:32, AdminAccessPage:44, PersonAccess:67, groupRows:188, RolePermissions:198, RoleMenu:280, PermissionCell:298, AdminPersonAccessPage:318, ProjectPermissions:378, SectionPanel:409

- `frontend/src/features/admin/adminApi.ts` (98 lines): useUserMutation:80

- `frontend/src/features/admin/AdminLayout.tsx` (107 lines): AdminLayout:29

- `frontend/src/features/admin/adminLegacy.css` (133 lines)

- `frontend/src/features/admin/AdminOrganisationFormPage.tsx` (312 lines): AdminOrganisationFormPage:35, NotFound:44, OrganisationForm:56

- `frontend/src/features/admin/AdminOrganisationsPage.tsx` (72 lines): AdminOrganisationsPage:10

- `frontend/src/features/admin/AdminSettingsPages.tsx` (172 lines): AdminSettingsPage:32, ProfilePanel:62, SecurityPanel:110, NotificationsPanel:114, PreferencesPanel:151

- `frontend/src/features/admin/AdminUi.tsx` (200 lines): useAdminTitle:9, usePopover:18, useDebounced:36, initials:45, Modal:52, Field:106, Back:117, Tabs:122, Icon:131, ShareLinkModal:143, MicrosoftAccountModal:178, ConfirmModal:189

- `frontend/src/features/admin/AdminUsersPage.tsx` (406 lines): UsersTabs:45, AdminUsersPage:56, NewEmployeeModal:176, InviteMemberModal:240, AccountModal:277

- `frontend/src/features/admin/Dialog.tsx` (92 lines): Dialog:15, Field:58, ConfirmDialog:81

- `frontend/src/features/admin/organisationsApi.ts` (143 lines): useOrgMutation:88

- `frontend/src/features/auth/authConfig.ts` (39 lines): loadAuthConfig:27

- `frontend/src/features/auth/AuthContext.tsx` (130 lines): AuthProvider:37, useAuth:126

- `frontend/src/features/auth/authService.ts` (64 lines): errorCode:8, toUser:23, signInWithPassword:38, fetchMe:50, logoutOnServer:58

- `frontend/src/features/auth/client/clientAuth.css` (60 lines)

- `frontend/src/features/auth/client/clientAuthService.ts` (51 lines): fetchInvitation:35

- `frontend/src/features/auth/client/ClientAuthShell.tsx` (70 lines): useClientLang:10, ClientAuthShell:32

- `frontend/src/features/auth/client/ClientLoginPage.tsx` (169 lines): ClientLoginPage:19

- `frontend/src/features/auth/client/ClientPages.tsx` (73 lines): ClientInvitePage:15, ClientCreateAccountPage:54, ClientAccessUnavailablePage:61

- `frontend/src/features/auth/client/clientStrings.ts` (75 lines)

- `frontend/src/features/auth/client/useInvitation.ts` (17 lines): useInvitation:6

- `frontend/src/features/auth/ForgotPasswordPage.tsx` (124 lines): ForgotPasswordPage:14

- `frontend/src/features/auth/login.css` (118 lines)

- `frontend/src/features/auth/LoginPage.tsx` (246 lines): viewForCode:18, LoginPage:27

- `frontend/src/features/auth/loginStrings.ts` (71 lines): initialLang:66

- `frontend/src/features/auth/microsoft.ts` (125 lines): wantsRemember:12, getApp:24, acquireMicrosoftToken:46, startMicrosoftSignIn:59, activateMicrosoftSession:72, completeMicrosoftRedirect:80, takeSignInError:101, signOutMicrosoft:112

- `frontend/src/features/auth/permissionsApi.ts` (22 lines)

- `frontend/src/features/auth/roles.ts` (7 lines)

- `frontend/src/features/auth/SetPasswordPage.tsx` (143 lines): SetPasswordPage:18

- `frontend/src/features/auth/types.ts` (10 lines)

- `frontend/src/features/changeRequests/AllChangeRequestsPage.tsx` (134 lines): AllChangeRequestsPage:25

- `frontend/src/features/changeRequests/changeRequests.css` (71 lines)

- `frontend/src/features/changeRequests/changeRequestsStaffApi.ts` (226 lines): usePendingChangeRequests:137, useAction:161, useStaffAddComment:219

- `frontend/src/features/changeRequests/ClientProjectRequest.tsx` (368 lines): ClientProjectRequest:34, StartReview:67, AssessmentForm:120, UnitSelect:307, Planning:317, Details:334

- `frontend/src/features/changeRequests/describeCrError.ts` (58 lines): describeCrError:42, crFieldErrors:52

- `frontend/src/features/changeRequests/impact.ts` (12 lines)

- `frontend/src/features/changeRequests/ManagerChangeRequests.tsx` (26 lines): StandaloneRequest:8, ManagerChangeRequestPage:19, AmChangeRequestPage:24

- `frontend/src/features/changeRequests/ProjectChangeRequestPage.tsx` (61 lines): ProjectChangeRequestPage:14, ChangeRequestView:20

- `frontend/src/features/changeRequests/ProjectChangeRequestsPage.tsx` (582 lines): ProjectChangeRequestsPage:43, ChangeRequestsView:54, RequestCard:99, workingDaysBetween:128, addWorkingDays:140, RequestDetail:153, Description:248, DatePicker:280, DateImpact:351, ImpactSummary:365, ImpactForm:377, DiscussionPrep:427, DecisionForm:471, DecisionRecord:512, Conversation:541

- `frontend/src/features/changeRequests/workflow.css` (54 lines)

- `frontend/src/features/changeRequests/WorkflowSteps.tsx` (38 lines): WorkflowSteps:10

- `frontend/src/features/client/ApprovalPanel.tsx` (84 lines): ApprovalPanel:16

- `frontend/src/features/client/changeRequestsApi.ts` (210 lines): useApiProjectId:87, useComments:112, useAttachments:121, useSubmitChangeRequest:130, useDecideRequest:158, useUploadAttachment:174, useAddComment:186, downloadAttachment:199

- `frontend/src/features/client/ClientAiReportDialog.tsx` (63 lines): ClientAiReportDialog:13

- `frontend/src/features/client/ClientChangeRequestsPage.tsx` (475 lines): ClientChangeRequestsPage:55, NewRequest:179, RequestCard:269, RequestPage:302

- `frontend/src/features/client/ClientContactsPage.tsx` (42 lines): ClientContactsPage:6

- `frontend/src/features/client/ClientHomePage.tsx` (183 lines): ClientHomePage:16

- `frontend/src/features/client/ClientLayout.tsx` (64 lines): titleFor:15, ClientLayout:26

- `frontend/src/features/client/ClientMilestonesPage.tsx` (152 lines): ClientMilestonesPage:60, MilestoneInfo:113

- `frontend/src/features/client/ClientOverviewPage.tsx` (166 lines): ClientOverviewPage:17

- `frontend/src/features/client/clientPortal.css` (352 lines)

- `frontend/src/features/client/clientPortalApi.ts` (72 lines): todayUtc:14, useToday:19, useClientPortal:37, useClientProject:62

- `frontend/src/features/client/ClientProjectLayout.tsx` (131 lines): ProjectSwitcher:22, ClientProjectLayout:60

- `frontend/src/features/client/ClientProjectsPage.tsx` (103 lines): ClientProjectsPage:14

- `frontend/src/features/client/ClientReportsPages.tsx` (272 lines): ClientReportsPage:24, SharedReportView:139, ClientReportPage:215

- `frontend/src/features/client/clientScreens.css` (398 lines)

- `frontend/src/features/client/format.ts` (39 lines): dateRange:20

- `frontend/src/features/client/icons.tsx` (108 lines): Icon:93

- `frontend/src/features/client/labels.ts` (54 lines)

- `frontend/src/features/client/Notifications.tsx` (93 lines): Notifications:21

- `frontend/src/features/client/notificationsApi.ts` (210 lines): headline:29, target:138, toItem:169, useNotificationFeed:181

- `frontend/src/features/client/portalMapper.ts` (148 lines): updateOf:80, projectOf:92, fetchClientPortal:138

- `frontend/src/features/client/portalPaths.ts` (48 lines): usePortalPaths:5

- `frontend/src/features/client/reportsApi.ts` (142 lines): useClientReport:24, downloadReportPdf:35, useReportAudience:87, useClientSharedReports:92, useClientSharedReport:105, useGenerateClientReport:120, downloadSharedReportPdf:130

- `frontend/src/features/client/slateRounded.css` (58 lines)

- `frontend/src/features/client/staffPortalMapper.ts` (237 lines): projectOf:118, fetchStaffPortal:214

- `frontend/src/features/client/StakeholderDialog.tsx` (121 lines): useSaveStakeholder:14, StakeholderDialog:32, useRemoveStakeholder:85, RemoveStakeholderDialog:94

- `frontend/src/features/client/types.ts` (155 lines)

- `frontend/src/features/client/ui.tsx` (91 lines): Bar:6, Badge:14, Kpi:18, MilestoneCard:29, LoadingCard:55, EmptyCard:65, ErrorCard:76, PortalPending:88

- `frontend/src/features/client/UserMenu.tsx` (65 lines): UserMenu:9

- `frontend/src/features/dashboard/dashboard.css` (104 lines)

- `frontend/src/features/dashboard/dashboardApi.ts` (52 lines)

- `frontend/src/features/dashboard/DashboardPage.tsx` (197 lines): DashboardPage:17, DashboardBody:48, GlanceCard:128, AttentionAreas:162

- `frontend/src/features/dataCenter/ChatPanel.tsx` (123 lines): ChatPanel:17

- `frontend/src/features/dataCenter/Composer.tsx` (146 lines): Composer:21

- `frontend/src/features/dataCenter/dataCenter.css` (93 lines)

- `frontend/src/features/dataCenter/dataCenterApi.ts` (94 lines): useDocuments:30, useRemoveDocument:44, postForm:53, uploadDocument:77, downloadDocument:83

- `frontend/src/features/dataCenter/DataCenterPage.tsx` (47 lines): DataCenterPage:14, DataCenter:20

- `frontend/src/features/dataCenter/describeDocumentError.ts` (21 lines): describeDocumentError:14

- `frontend/src/features/dataCenter/DocumentsPanel.tsx` (191 lines): DocumentsPanel:32

- `frontend/src/features/dataCenter/format.ts` (26 lines): when:7, refuseFile:22

- `frontend/src/features/dataCenter/messagesApi.ts` (108 lines): withNewest:32, useMessages:45, useOlderMessages:65, sendMessage:84, markRemoved:101

- `frontend/src/features/dataCenter/UploadList.tsx` (47 lines): UploadList:5

- `frontend/src/features/dataCenter/useUploadQueue.ts` (66 lines): check:21, useUploadQueue:28

- `frontend/src/features/developer/developer.css` (292 lines)

- `frontend/src/features/developer/DeveloperLayout.tsx` (134 lines): titleFor:14, NotificationsMenu:29, DeveloperLayout:83

- `frontend/src/features/developer/devNotifications.ts` (88 lines): ago:60, useDevNotifications:73

- `frontend/src/features/developer/devUi.tsx` (223 lines): Avatar:24, PriorityMark:33, fmtDate:59, useDevFilter:67, FilterBar:115, Dropdown:166, Pager:195, useEscape:215

- `frontend/src/features/errors/ErrorPages.tsx` (24 lines): ErrorPage:6

- `frontend/src/features/manager/manager.css` (121 lines)

- `frontend/src/features/manager/managerDashboardApi.ts` (77 lines): eventHeadline:66

- `frontend/src/features/manager/ManagerDashboardPage.tsx` (118 lines): ManagerDashboardPage:15

- `frontend/src/features/manager/ManagerLayout.tsx` (83 lines): titleFor:16, ManagerLayout:39

- `frontend/src/features/manager/ManagerMyTasksPage.tsx` (62 lines): ManagerMyTasksPage:12

- `frontend/src/features/manager/managerOverview.css` (79 lines)

- `frontend/src/features/manager/ManagerOverviewPage.tsx` (162 lines): ManagerOverviewPage:34

- `frontend/src/features/manager/ManagerPmScreens.tsx` (44 lines): ManagerPmScope:16, ManagerPmProject:25

- `frontend/src/features/manager/ManagerStakeholdersPage.tsx` (78 lines): ManagerStakeholdersPage:14

- `frontend/src/features/manager/ManagerTeamPage.tsx` (222 lines): position:26, ManagerTeamPage:37, Stat:60, Capacity:66, CapacityRow:105, projectLine:155, Workload:161

- `frontend/src/features/manager/teamApi.ts` (84 lines)

- `frontend/src/features/milestones/milestones.css` (84 lines)

- `frontend/src/features/milestones/milestonesApi.ts` (95 lines): nextMilestone:92

- `frontend/src/features/milestones/MilestonesPage.tsx` (295 lines): MilestonesPage:21, RoadmapChart:68, ProjectProgress:91, Timeline:123, MilestoneDialog:206

- `frontend/src/features/portfolioHealth/attentionApi.ts` (88 lines): useRefresh:51

- `frontend/src/features/portfolioHealth/AttentionSection.tsx` (154 lines): AttentionSection:30, AttentionCard:47, AttentionDialog:106

- `frontend/src/features/portfolioHealth/BlockedTasksSection.tsx` (92 lines): BlockedTasksSection:16

- `frontend/src/features/portfolioHealth/ClientTeamSection.tsx` (217 lines): Stamp:40, ClientTeamSection:56, ClientEdit:118, TeamEdit:129, ClientStatusDialog:140, TeamBlockerDialog:180

- `frontend/src/features/portfolioHealth/HealthSection.tsx` (143 lines): reasonText:16, HealthSection:50

- `frontend/src/features/portfolioHealth/portfolioHealth.css` (169 lines)

- `frontend/src/features/portfolioHealth/portfolioHealthApi.ts` (294 lines): useRefreshHealth:137, downloadPortfolioPdf:211

- `frontend/src/features/portfolioHealth/PortfolioHealthPage.tsx` (207 lines): PortfolioHealthPage:55, EditDialog:166, Summary:198

- `frontend/src/features/portfolioHealth/PortfolioRoadmap.tsx` (153 lines): PortfolioRoadmap:15, Chart:42, ProjectLane:89

- `frontend/src/features/portfolioHealth/projectHealthReport.css` (37 lines)

- `frontend/src/features/portfolioHealth/ProjectHealthReportPage.tsx` (183 lines): downloadReportPdf:41, useLinks:53, targetOf:61, HealthCard:71, Key:119, ProjectHealthReportPage:131

- `frontend/src/features/portfolioHealth/ProjectName.tsx` (36 lines): useProjectPath:7, ProjectLink:14, ProjectName:21, ReportLink:31

- `frontend/src/features/portfolioHealth/weeks.ts` (35 lines): roadmapWindow:27

- `frontend/src/features/preProjects/OfferSection.tsx` (282 lines): VersionList:44, PlanEditor:70, OfferFormDialog:114, CreateProjectDialog:141, OfferPanel:195, PreProjectOffer:267

- `frontend/src/features/preProjects/PreProjectCreate.tsx` (113 lines): CreatePreProjectDialog:23

- `frontend/src/features/preProjects/PreProjectDocuments.tsx` (58 lines): PreProjectDocuments:13

- `frontend/src/features/preProjects/preProjects.css` (71 lines)

- `frontend/src/features/preProjects/preProjectsApi.ts` (296 lines): useUpdatePreProject:146, useOfferMutations:163, useCreateProjectFromOffer:195, useUploadProjectOffer:211, downloadOffer:225, useCreatePreProject:245, useUploadPreProjectDocument:273, downloadPreProjectDocument:285

- `frontend/src/features/preProjects/PreProjectsPages.tsx` (360 lines): usePreProjectPaths:26, Denied:37, PreProjectsPage:42, Field:112, PreProjectDetailPage:117, ProjectLink:147, ReadOnlyHeader:154, PreProjectForm:173, PreProjectSettings:276, ProjectOfferPage:338

- `frontend/src/features/profile/meApi.ts` (87 lines): useUpdatePhone:30, useSetNotificationSetting:50

- `frontend/src/features/profile/pmAccount.css` (58 lines)

- `frontend/src/features/profile/PmAccountPages.tsx` (175 lines): Frame:21, Switch:46, PmProfilePage:50, PmSecurityPage:110, PmNotificationsPage:118, PmPreferencesPage:152

- `frontend/src/features/profile/profile.css` (54 lines)

- `frontend/src/features/profile/ProfilePage.tsx` (224 lines): ProfilePage:14

- `frontend/src/features/profile/securitySection.css` (34 lines)

- `frontend/src/features/profile/SecuritySection.tsx` (99 lines): SecDialog:13, SecuritySection:31

- `frontend/src/features/profile/usePasswordChange.ts` (38 lines): usePasswordChange:11

- `frontend/src/features/projects/backlog.css` (161 lines)

- `frontend/src/features/projects/board.css` (177 lines)

- `frontend/src/features/projects/CardPickers.tsx` (142 lines): CardMenu:16, CardPriority:93, CardAssignee:112

- `frontend/src/features/projects/ManagePhases.tsx` (158 lines): ManagePhases:21

- `frontend/src/features/projects/MemberPicker.tsx` (123 lines): MemberPicker:24

- `frontend/src/features/projects/pmForm.css` (51 lines)

- `frontend/src/features/projects/pmIcons.tsx` (21 lines): PmIcon:4

- `frontend/src/features/projects/pmProjects.css` (48 lines)

- `frontend/src/features/projects/pmSettings.css` (172 lines)

- `frontend/src/features/projects/ProjectBoardPage.tsx` (278 lines): ProjectBoardPage:45

- `frontend/src/features/projects/ProjectFormPage.tsx` (297 lines): validate:55, ProjectCreatePage:96, ProjectEditPage:100, ProjectForm:110

- `frontend/src/features/projects/ProjectLayout.tsx` (147 lines): ClosedProject:21, ProjectSwitcher:51, ProjectLayout:82

- `frontend/src/features/projects/ProjectOverviewPage.tsx` (177 lines): ProjectOverviewPage:42

- `frontend/src/features/projects/projects.css` (167 lines)

- `frontend/src/features/projects/projectsApi.ts` (115 lines): parseApiError:105

- `frontend/src/features/projects/ProjectSettingsPages.tsx` (388 lines): SettingsTabs:24, ProjectSettingsPage:35, ProjectPeoplePage:218, ProjectMemberPage:320, ClientContactsPanel:363

- `frontend/src/features/projects/ProjectsPage.tsx` (137 lines): ProjectGrid:20, ProjectsPage:75

- `frontend/src/features/projects/projectUi.ts` (58 lines): formatDate:21, todayIso:28, addDaysIso:37, daysOverdue:45, healthOf:54

- `frontend/src/features/projects/ProjectViews.tsx` (297 lines): TaskTable:27, SheetPager:79, ProjectListPage:99, ProjectMembersPage:252

- `frontend/src/features/projects/QuickCreate.tsx` (121 lines): QuickCreate:21

- `frontend/src/features/projects/StatusParts.tsx` (199 lines): StatusMenu:16, RenameInput:68, StatusCreator:109

- `frontend/src/features/projects/taskStatsApi.ts` (55 lines)

- `frontend/src/features/projects/types.ts` (71 lines)

- `frontend/src/features/reports/aiReport.ts` (39 lines): describeAiError:25

- `frontend/src/features/reports/AiReportFields.tsx` (90 lines): PeriodFields:25, PromptField:51, AiStatus:78

- `frontend/src/features/reports/ProjectReportsPages.tsx` (575 lines): periodText:63, StateBadge:73, ProjectReportsPage:83, cleanFilters:206, FilterFields:222, AiAudience:285, ReportDialog:305, SendPanel:409, ProjectReportPage:453

- `frontend/src/features/reports/reports.css` (180 lines)

- `frontend/src/features/reports/ReportSections.tsx` (47 lines): ReportSections:11

- `frontend/src/features/reports/reportsStaffApi.ts` (157 lines): useCreateReport:116, useUpdateReport:125, useShareReport:136, downloadStaffReportPdf:146

- `frontend/src/features/requirements/AcceptanceFlow.tsx` (170 lines): Field:16, AcceptanceFlow:25

- `frontend/src/features/requirements/ProjectRequirementsPage.tsx` (139 lines): RequirementsSection:24, RequirementForm:79

- `frontend/src/features/requirements/requirementDetail.css` (34 lines)

- `frontend/src/features/requirements/RequirementDetailPage.tsx` (65 lines): RequirementDetailPage:14

- `frontend/src/features/requirements/requirements.css` (53 lines)

- `frontend/src/features/requirements/requirementsApi.ts` (194 lines): useCreateRequirement:96, useUpdateRequirement:105, usePublishRequirement:117, useRespond:179

- `frontend/src/features/tasks/AssigneeSelect.tsx` (114 lines): AssigneeSelect:17

- `frontend/src/features/tasks/BlockedDialog.tsx` (44 lines): BlockedDialog:6

- `frontend/src/features/tasks/DatePicker.tsx` (155 lines): DatePicker:37

- `frontend/src/features/tasks/jiraApi.ts` (80 lines): exportTasks:69

- `frontend/src/features/tasks/JiraImportDialog.tsx` (132 lines): JiraImportDialog:15

- `frontend/src/features/tasks/LabelPicker.tsx` (123 lines): LabelChips:9, LabelPicker:23

- `frontend/src/features/tasks/MentionInput.tsx` (62 lines): MentionInput:22

- `frontend/src/features/tasks/myWorkApi.ts` (39 lines)

- `frontend/src/features/tasks/MyWorkPage.tsx` (204 lines): MyWorkPage:42, MyWorkBody:73, FocusPanel:118, AttentionPanel:154

- `frontend/src/features/tasks/OptionSelect.tsx` (72 lines): OptionSelect:17

- `frontend/src/features/tasks/PrioritySelect.tsx` (88 lines): PriorityIndicator:19, PrioritySelect:33

- `frontend/src/features/tasks/QuickCreateTask.tsx` (62 lines): QuickCreateTask:8

- `frontend/src/features/tasks/RelatedTaskDrawer.tsx` (102 lines): RelatedTaskDrawer:23

- `frontend/src/features/tasks/StatusSelect.tsx` (76 lines): StatusSelect:16

- `frontend/src/features/tasks/TaskCreatePage.tsx` (129 lines): TaskCreatePage:11

- `frontend/src/features/tasks/taskDetail.css` (405 lines)

- `frontend/src/features/tasks/TaskDetailPage.tsx` (826 lines): Row:57, TaskDetailPage:68

- `frontend/src/features/tasks/taskLinksApi.ts` (57 lines): useAddTaskLink:41, useRemoveTaskLink:51

- `frontend/src/features/tasks/TaskParts.tsx` (442 lines): Avatar:60, TaskRow:68, TaskGroup:167, useSeenAssignees:229, FilterMenu:253, TaskFilters:344

- `frontend/src/features/tasks/tasks.css` (163 lines)

- `frontend/src/features/tasks/tasksApi.ts` (461 lines): downloadAttachment:452

- `frontend/src/features/tasks/useUrlFilter.ts` (55 lines): useUrlFilter:15

- `frontend/src/layouts/AppLayout.tsx` (88 lines): AppLayout:14

- `frontend/src/layouts/DevProjectsNav.tsx` (49 lines): DevProjectsNav:8

- `frontend/src/layouts/pmShell.css` (171 lines)

- `frontend/src/main.tsx` (14 lines)

- `frontend/src/redirect.ts` (5 lines)

- `frontend/src/shared/api/client.ts` (237 lines): parseRetryAfter:17, describeApiError:26, putKept:76, dropKept:84, isExpired:124, endSession:135, refreshToken:146, setTokenRefresher:176, hasMicrosoftSession:185, applyAuth:194, publicApi:210, api:223

- `frontend/src/shared/config/env.ts` (3 lines)

- `frontend/src/shared/prefs/cookies.ts` (19 lines): readCookie:3, writeCookie:12

- `frontend/src/shared/prefs/de.ts` (2168 lines)

- `frontend/src/shared/prefs/PrefsContext.tsx` (77 lines): PrefsProvider:35, usePrefs:73

- `frontend/src/shared/prefs/translate.ts` (9 lines)

- `frontend/src/shared/styles/global.css` (225 lines)

- `frontend/src/shared/ui/bellBadge.css` (8 lines)

- `frontend/src/shared/ui/BellBadge.tsx` (16 lines): BellIcon:5

- `frontend/src/shared/ui/PagePlaceholder.tsx` (21 lines): PagePlaceholder:11

- `frontend/src/shared/ui/Pill.tsx` (27 lines): Pill:6, ProgressBar:17

- `frontend/src/shared/ui/States.tsx` (44 lines): LoadingState:5, EmptyState:20, ErrorState:31

- `frontend/src/shared/ui/ThemeToggle.tsx` (28 lines): ThemeToggle:3

- `frontend/src/shared/ui/toast.css` (12 lines)

- `frontend/src/shared/ui/Toast.tsx` (63 lines): ToastProvider:22, useToast:59

- `frontend/src/shared/ui/ui.css` (56 lines)
