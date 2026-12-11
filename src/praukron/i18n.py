"""Offline dashboard catalogues; authored prose is an opaque interpolation.

Messages use their English copy as stable keys. The HTML boundary localizes
text and accessible names, never identifiers, links, form values or records.
"""

from __future__ import annotations

import html
import json
import re
from functools import lru_cache
from html.parser import HTMLParser

START, END = '\ue000', '\ue001'


def verbatim(value: object) -> str:
    return START + str(value).replace(START, '').replace(END, '') + END


def unmark(value: str) -> str:
    return value.replace(START, '').replace(END, '')


# These fields carry machine identifiers, enums or dates, never authored prose.
# New compiled fields are protected by default, including nested projections.
TECHNICAL_FIELDS = frozenset('''
id currentPhase language generator generatorVersion authority file anchor
status state class evidenceClass validation domain domainSource phase module ac
exitAuthority exitAuthorityStatus task tasks phases modules deps blocks inherits
decisions assumptions references responses reconciledBy appliesTo verifiedBy affects
origin type kind subject blockers actor variant impact action notify decision
response target retryOf parent code severity destination source documents
date time start finish claimed estimate criticalPath unscheduled inFlight ready blocked wip
unfinishedExecution unmetCriteria blocking affected relevant active ownerAction
open openHigh openPermission openOnCurrentWork openOnExits ownerHeld
awaitingReconciliation validationCounts reserved
events externalBlockers unresolvedFailures linkedTasks introducedBy triggerState
affectingExecution affectingCriticalPath affectingGate
supersedes relatedEvents failedEvents holders transitiveHuman future criterion
failedCriteria waitsOn where logins files symbols
frontier resolved outOfScope awaitingOwner
'''.split())
TECHNICAL_PATHS = frozenset({('tasks', 'debt'), ('operations', 'events', 'outcome')})
IDENTIFIER_MAPS = frozenset({('mission', 'states'), ('mission', 'runtime'), ('execution', 'externalBlockers')})
# These fields are compiler-written, including copies in nested projections.
GENERATED_FIELDS = frozenset({'detail', 'unblock', 'message'})
GENERATED_SUFFIXES = frozenset({('mainBlocker', 'reason'), ('roots', 'reason')})


def protect(data):
    """Copy the display model; all prose is opaque unless explicitly generated."""
    def walk(value, path=()):
        if isinstance(value, dict):
            return {key: walk(child, path + (key,)) for key, child in value.items()}
        if isinstance(value, list):
            return [walk(child, path) for child in value]
        if not isinstance(value, str) or not value:
            return value
        key = path[-1] if path else ''
        if key in TECHNICAL_FIELDS or path in TECHNICAL_PATHS or path[:2] in IDENTIFIER_MAPS:
            return value
        # These projections contain compiler-authored interface explanations.
        if (key in GENERATED_FIELDS or path[-2:] in GENERATED_SUFFIXES
                or key == 'note' and 'review' in path
                or path[0] == 'assumptionReport' and key == 'assumption'):
            return value
        if key == 'recorded':
            match = re.fullmatch(r'(\d{4}-\d{2}-\d{2})(.*)', value, re.S)
            if match:
                return match[1] + (verbatim(match[2]) if match[2] else '')
        return verbatim(value)

    result = walk(data)
    task_ids = {task['id'] for task in data['tasks']}
    for root in result['mission']['roots']:
        if root['id'] not in task_ids:
            root['title'] = unmark(root['title'])  # Generated missing-record label.
    for group, originals in zip(result['mission']['review'].values(), data['mission']['review'].values()):
        for item, original in zip(group, originals):
            if original['kind'] == 'validation':
                title = original['title']
                item['title'] = ('Owner action: ' + verbatim(title[14:])
                                 if title.startswith('Owner action: ') else title)
    return result


# One entry per language: native name, date order, and the complete messages.
_VI = {
    'Approve selected': 'Duyệt các mục đã chọn',
    'Select': 'Chọn',
    'Confirm': 'Xác nhận',
    '{count} selected': 'Đã chọn {count} mục',
    'selected': 'mục đã chọn',
    'To approve, run': 'Để duyệt, chạy',
    'Recording approval…': 'Đang ghi phản hồi duyệt…',
    'no longer available for approval; reload Review. Nothing was recorded.': 'không còn sẵn sàng để duyệt; tải lại trang Duyệt. Chưa ghi phản hồi nào.',
    'verification requires a GitHub login named in Owners. Nothing was recorded.': 'để xác minh, cần đăng nhập GitHub bằng tài khoản có tên trong Owners. Chưa ghi phản hồi nào.',
    'Missing dependency record': 'Thiếu hồ sơ công việc phụ thuộc',
    'Dependency record is missing.': 'Chưa có hồ sơ công việc phụ thuộc.',
    'Explicit BLOCKED status or recorded failure; inspect evidence.': 'Công việc được ghi là bị chặn hoặc có lỗi; hãy kiểm tra bằng chứng.',
    'Upcoming owner decision blocking current work': 'Quyết định sắp tới của chủ dự án đang chặn công việc hiện tại',
    'Verified.': 'Đã xác minh.',
    '{done} of {total} execution tasks done': '{done}/{total} công việc đã xong',
    '{matching} of {total} tasks match': '{matching}/{total} công việc khớp bộ lọc',
    '{matching} of {total} task matches': '{matching}/{total} công việc khớp bộ lọc',
    '{done} of {total} tasks complete': '{done}/{total} công việc đã xong',
    '{shown} of {total}': '{shown}/{total}',
    'Home': 'Trang chủ', 'Work': 'Công việc', 'Review': 'Duyệt', 'Audit': 'Kiểm tra',
    'Language': 'Ngôn ngữ', 'Theme': 'Giao diện', 'System': 'Theo hệ thống', 'Light': 'Sáng', 'Dark': 'Tối',
    'Search everything': 'Tìm kiếm tất cả', 'Search records': 'Tìm trong hồ sơ', 'Close': 'Đóng',
    'Task, decision, assumption, or recorded words…': 'Công việc, quyết định, giả định hoặc nội dung đã ghi…',
    'Search by ID, title or recorded words.': 'Tìm theo mã, tiêu đề hoặc nội dung đã ghi.',
    'Nothing matched. Try an ID or fewer words.': 'Không tìm thấy. Hãy thử mã hoặc ít từ hơn.',
    'results. Use arrow keys or Tab to navigate.': 'kết quả. Dùng phím mũi tên hoặc Tab để di chuyển.',
    'result. Use arrow keys or Tab to navigate.': 'kết quả. Dùng phím mũi tên hoặc Tab để di chuyển.',
    'task matches': 'công việc phù hợp',
    'Search decision ID or title…': 'Tìm mã hoặc tiêu đề quyết định…',
    'Search task ID, title, file or symbol…': 'Tìm mã, tiêu đề, tệp hoặc ký hiệu của công việc…',
    'Search decisions': 'Tìm quyết định', 'Search tasks': 'Tìm công việc',
    'Search assumptions': 'Tìm giả định', 'Filter assumptions…': 'Lọc giả định…',
    'Workspaces': 'Không gian làm việc', 'Active filters': 'Bộ lọc đang dùng', 'Filtered by': 'Đang lọc theo',
    'Clear all': 'Xóa bộ lọc', 'Show all': 'Hiện tất cả', 'Remove filter': 'Bỏ bộ lọc',
    'Filters cleared': 'Đã xóa bộ lọc', 'tasks match': 'công việc phù hợp', 'selected': 'đã chọn',
    'No task here matches the active filters.': 'Không có công việc phù hợp với bộ lọc.',
    'item hidden by the active filters.': 'mục bị bộ lọc ẩn.', 'items hidden by the active filters.': 'mục bị bộ lọc ẩn.',
    'Current phase': 'Giai đoạn hiện tại', 'current phase (none)': 'giai đoạn hiện tại (chưa có)',
    'current phase': 'giai đoạn hiện tại', 'Phase timeline': 'Tiến trình các giai đoạn',
    'Current': 'Hiện tại', 'Completed': 'Hoàn thành', 'Upcoming': 'Sắp tới', 'Ready': 'Sẵn sàng',
    'In progress': 'Đang làm', 'Waiting for human': 'Chờ bạn quyết định',
    'Waiting for dependencies': 'Đang chờ phụ thuộc', 'Waiting for deps': 'Chờ phụ thuộc',
    'Blocked by failure': 'Bị chặn do lỗi', 'Blocked': 'Bị chặn',
    'waiting for dependencies': 'đang chờ phụ thuộc', 'waiting for human': 'chờ bạn quyết định',
    'blocked by failure': 'bị chặn do lỗi', 'in progress': 'đang làm',
    'completed': 'hoàn thành', 'upcoming': 'sắp tới', 'ready': 'sẵn sàng',
    'Next human action': 'Việc cần bạn quyết', 'Next phase gate': 'Điều kiện chuyển giai đoạn',
    'Root blocker': 'Nguyên nhân chặn', 'Root blockers': 'Nguyên nhân chặn', 'Work in progress': 'Công việc đang làm',
    'No current phase': 'Chưa có giai đoạn hiện tại', 'No phase is active.': 'Chưa có giai đoạn đang thực hiện.',
    'No phase outcome recorded.': 'Chưa ghi kết quả cần đạt của giai đoạn.',
    'No modules recorded for this phase.': 'Chưa ghi mô-đun cho giai đoạn này.', 'Modules in this phase': 'Mô-đun trong giai đoạn này',
    'No phase exit pending': 'Không có giai đoạn chờ kết thúc', 'Ready to exit': 'Sẵn sàng kết thúc giai đoạn',
    'No active root blocker recorded': 'Chưa ghi nguyên nhân chặn đang có hiệu lực',
    'None. No active agent sessions are recorded.': 'Không có. Chưa ghi phiên tác nhân đang hoạt động.',
    'No direct human decision is actionable now. Continue ready work or inspect upcoming decisions.': 'Hiện chưa có quyết định nào cần bạn xử lý. Hãy tiếp tục công việc sẵn sàng hoặc xem các quyết định sắp tới.',
    'Open Review →': 'Mở mục Duyệt →', 'Owner authority is required for': 'Cần chủ dự án quyết định về',
    'downstream tasks depend on it. Other dependencies may still apply.': 'công việc phía sau phụ thuộc vào việc này. Các phụ thuộc khác vẫn có thể còn.',
    'in Review →': 'trong mục Duyệt →', 'Validate:': 'Xác nhận giả định:',
    'Provisional assumption affecting': 'Giả định tạm thời ảnh hưởng đến',
    'unfinished tasks. A response requires agent reconciliation; it does not itself unblock work.': 'công việc chưa hoàn thành. Tác nhân cần cập nhật theo phản hồi; phản hồi chưa tự gỡ chặn công việc.',
    'Inspect assumption and respond →': 'Xem giả định và phản hồi →',
    'owner actions': 'việc cần chủ dự án xử lý', 'owner action': 'việc cần chủ dự án xử lý',
    'assumptions to validate': 'giả định cần xác nhận', 'assumption to validate': 'giả định cần xác nhận',
    'Execution completion': 'Tiến độ thực hiện', 'Validation strength': 'Mức độ kiểm chứng',
    'Operations activity': 'Hoạt động vận hành', 'Project figures': 'Số liệu dự án',
    'tasks done': 'công việc hoàn thành', 'reviewed or verified': 'đã duyệt hoặc xác minh',
    'recorded events': 'sự kiện đã ghi', 'Inspect work and dependencies →': 'Xem công việc và phụ thuộc →',
    'Latest recorded chronicle date': 'Ngày ghi nhật ký dự án gần nhất', 'Not recorded': 'Chưa ghi',
    'Execution': 'Thực hiện', 'Current work': 'Công việc hiện tại', 'All work': 'Tất cả công việc',
    'Current phase, work in progress and their prerequisites. The full registry below always includes every task.': 'Giai đoạn hiện tại, công việc đang làm và các việc cần hoàn thành trước. Danh sách bên dưới luôn gồm tất cả công việc.',
    'Work scope': 'Phạm vi công việc', 'Work inspection': 'Xem chi tiết công việc',
    'Nothing ready': 'Chưa có việc sẵn sàng', 'waiting for you': 'việc chờ bạn',
    'Execution states, scroll horizontally for more': 'Trạng thái công việc; cuộn ngang để xem thêm',
    'overall': 'tổng cộng', 'more': 'mục nữa', 'No tasks in': 'Không có công việc ở trạng thái',
    'for the selected scope.': 'trong phạm vi đã chọn.', 'Responsible:': 'Người phụ trách:',
    'Authority:': 'Thẩm quyền:', 'unassigned': 'chưa phân công', 'Runtime: unknown': 'Thời gian chạy: chưa rõ',
    'Upcoming: not in current phase': 'Sắp tới: ngoài giai đoạn hiện tại',
    'Direct human action': 'Việc cần người quyết định', 'Upcoming owner decision': 'Quyết định sắp tới của chủ dự án',
    'Direct technical blocker': 'Nguyên nhân chặn kỹ thuật', 'future obligation': 'trách nhiệm trong tương lai',
    'Cause, evidence and affected tasks': 'Nguyên nhân, bằng chứng và công việc bị ảnh hưởng',
    'Cause:': 'Nguyên nhân:', 'Transitive impact:': 'Ảnh hưởng gián tiếp:',
    'Resolving this cause removes this dependency; other roots may still block these tasks.': 'Xử lý nguyên nhân này sẽ gỡ một phụ thuộc; các nguyên nhân khác vẫn có thể chặn những công việc này.',
    'No root blockers recorded. Waiting for ordinary dependencies is not a failure.': 'Chưa ghi nguyên nhân chặn. Chờ công việc phụ thuộc hoàn thành không phải là lỗi.',
    'No unfinished downstream tasks.': 'Không có công việc phía sau chưa hoàn thành.',
    'active root blockers': 'nguyên nhân chặn đang có hiệu lực', 'distinct downstream tasks': 'công việc phía sau không trùng lặp',
    'future owner obligations.': 'trách nhiệm sắp tới của chủ dự án.',
    'Next gate & milestones': 'Điều kiện và mốc tiếp theo', 'Next milestones': 'Mốc tiếp theo',
    'No upcoming milestone recorded.': 'Chưa ghi mốc sắp tới.', 'Critical path': 'Đường găng',
    'Task registry': 'Danh sách công việc', 'Full task registry': 'Danh sách đầy đủ công việc',
    'All tasks': 'Tất cả công việc', 'Phases': 'Giai đoạn', 'Product hierarchy': 'Cấu trúc sản phẩm',
    'Breakdown': 'Phân tích', 'Execution breakdown and progress': 'Phân tích và tiến độ thực hiện',
    'Execution progress': 'Tiến độ thực hiện', 'Execution completion by phase': 'Tiến độ theo giai đoạn',
    'Execution status breakdown': 'Phân bố trạng thái công việc', 'Scope': 'Phạm vi',
    'Done / total': 'Hoàn thành / tổng', 'Completion': 'Tiến độ', 'Tasks / total': 'Công việc / tổng',
    'No tasks': 'Không có công việc', 'no tasks': 'không có công việc', 'Zero tasks:': 'Trạng thái không có công việc:',
    'No execution tasks recorded.': 'Chưa ghi công việc thực hiện.', 'No phase': 'Không thuộc giai đoạn',
    'Phase-independent': 'Độc lập với giai đoạn', 'No module': 'Chưa có mô-đun', 'More modules': 'Mô-đun khác',
    'tasks complete': 'công việc hoàn thành', 'Task completion': 'Tiến độ công việc',
    'Criteria passed, started work': 'Tiêu chí đạt của công việc đã bắt đầu',
    'Reviewed or verified tasks': 'Công việc đã duyệt hoặc xác minh', 'Gate readiness': 'Mức sẵn sàng của điều kiện chuyển giai đoạn',
    'of all execution tasks': 'trong tổng công việc thực hiện', 'more in work not started': 'tiêu chí thuộc công việc chưa bắt đầu',
    'not run': 'chưa chạy', 'fail': 'không đạt', 'Clear': 'Không có vấn đề',
    'Task': 'Công việc', 'Tasks': 'Công việc', 'Title': 'Tiêu đề', 'Phase': 'Giai đoạn',
    'Module': 'Mô-đun', 'Domain': 'Lĩnh vực', 'Status': 'Trạng thái', 'State': 'Trạng thái',
    'Validation': 'Kiểm chứng', 'Strength': 'Mức độ', 'Share': 'Tỷ lệ',
    'execution': 'thực hiện', 'operations': 'vận hành', 'Project operations': 'Vận hành dự án',
    'DONE': 'Hoàn thành', 'WIP': 'Đang làm', 'BLOCKED': 'Bị chặn', 'TODO': 'Chưa làm',
    'HUMAN_VERIFIED': 'Chủ dự án đã xác minh', 'DELEGATE_VERIFIED': 'Tác nhân được ủy quyền đã xác minh', 'AI_REVIEWED': 'AI đã duyệt', 'SYNTHETIC': 'Kiểm chứng tổng hợp', 'UNTESTED': 'Chưa duyệt',
    'PASS': 'Đạt', 'FAIL': 'Không đạt', 'NOT_RUN': 'Chưa chạy', 'MISSING': 'Thiếu',
    'COMPLETE': 'Hoàn thành', 'ACTIVE': 'Đang thực hiện', 'EXIT_PENDING': 'Chờ kết thúc',
    'GREEN': 'Đạt', 'RED': 'Chưa đạt', 'YELLOW': 'Cần chú ý', 'UNKNOWN': 'Chưa rõ',
    'OPEN': 'Chưa xử lý', 'CONFIRMED': 'Đã xác nhận', 'REVISED': 'Đã sửa', 'REJECTED': 'Đã bác bỏ', 'WITHDRAWN': 'Đã rút lại',
    'HIGH': 'Cao', 'MEDIUM': 'Trung bình', 'LOW': 'Thấp', 'ACCEPTED': 'Đã chấp nhận',
    'SUPERSEDED': 'Đã thay thế', 'PROPOSED': 'Đề xuất', 'RECONSTRUCTED': 'Tái dựng', 'Reconstructed': 'Tái dựng',
    'Human decision inbox': 'Việc cần bạn quyết', 'Answering live': 'Đang nhận phản hồi',
    'Actionable now': 'Cần xử lý ngay', 'Upcoming decisions': 'Quyết định sắp tới',
    'Assumptions requiring validation': 'Giả định cần xác nhận', 'Previously answered': 'Đã phản hồi',
    'No items.': 'Không có mục nào.', 'Nothing waits for you.': 'Không có việc chờ bạn.',
    'Each card starts at OK. A card you open or mark reviewed is confirmed when you submit. Unopened cards record nothing.': 'Mỗi thẻ mặc định là Đồng ý. Khi gửi, chỉ những thẻ bạn đã mở hoặc đánh dấu đã xem mới được xác nhận. Thẻ chưa mở không ghi phản hồi.',
    'This page is read-only. To answer, run': 'Trang này chỉ để xem. Để phản hồi, chạy',
    'Owner decisions are separate from agent work. Assumptions are provisional, never approval.': 'Quyết định của chủ dự án được tách khỏi công việc của tác nhân. Giả định chỉ là tạm thời, chưa phải phê duyệt.',
    'Filter assumptions and review order': 'Lọc giả định và thứ tự duyệt', 'No assumptions to filter.': 'Không có giả định để lọc.',
    'Ordered by immediate impact, recorded permission or HIGH-impact sensitivity, then downstream cost. Permission or HIGH-impact sensitivity is the recorded proxy for irreversible consequences.': 'Sắp xếp theo ảnh hưởng trước mắt, quyền truy cập hoặc mức ảnh hưởng Cao đã ghi, rồi đến chi phí của công việc phía sau. Quyền truy cập và mức ảnh hưởng Cao giúp nhận diện hậu quả khó đảo ngược.',
    'Impact': 'Ảnh hưởng', 'Kind': 'Loại', 'permission': 'quyền truy cập', 'Permission': 'Quyền truy cập',
    'Assumed:': 'Giả định:', 'Why:': 'Cơ sở:', 'Applied in:': 'Áp dụng tại:', 'If revised:': 'Nếu sửa lại:',
    'Already rests on it:': 'Đã dựa vào giả định:', 'The agent assumed an access rule:': 'Tác nhân đã giả định quy tắc truy cập:',
    'the agent reconciles': 'tác nhân cập nhật', 'and names what changed in': 'và ghi rõ thay đổi trong',
    'Responses': 'Phản hồi', 'No response yet.': 'Chưa có phản hồi.',
    'Answered; waiting for the agent to reconcile it.': 'Đã phản hồi; đang chờ tác nhân cập nhật.',
    'To respond, run': 'Để phản hồi, chạy', 'and open the link it prints. This page is read-only.': 'và mở liên kết được in ra. Trang này chỉ để xem.',
    'awaiting the agent': 'chờ tác nhân', 'affected unfinished tasks:': 'công việc chưa hoàn thành bị ảnh hưởng:',
    'Owner response awaits agent reconciliation.': 'Phản hồi của chủ dự án đang chờ tác nhân cập nhật.',
    'Access rule needs owner validation.': 'Quy tắc truy cập cần chủ dự án xác nhận.',
    'Provisional choice needs owner validation.': 'Lựa chọn tạm thời cần chủ dự án xác nhận.',
    'Previously answered assumption; retained for reference.': 'Giả định đã được phản hồi, giữ lại để tham khảo.',
    'Inspect reconciliation': 'Xem cập nhật theo phản hồi', 'Review response options': 'Xem lựa chọn phản hồi',
    'Inspect record': 'Xem hồ sơ', 'No task linked': 'Chưa liên kết công việc',
    'Affects:': 'Ảnh hưởng:', 'This is an access rule the agent assumed:': 'Đây là quy tắc truy cập tác nhân đã giả định:',
    'OK confirms it as the rule.': 'Đồng ý sẽ xác nhận quy tắc này.', 'OK': 'Đồng ý',
    'Mark reviewed': 'Đánh dấu đã xem', 'Feedback': 'Góp ý', 'Revise': 'Sửa lại', 'Reject': 'Bác bỏ', 'Guide': 'Hướng dẫn',
    'Your words, recorded verbatim': 'Nội dung của bạn sẽ được ghi nguyên văn', 'Action for': 'Hành động cho', 'Feedback on': 'Góp ý về',
    'Guidance on': 'Hướng dẫn cho', 'Guidance for the agent on': 'Hướng dẫn tác nhân về',
    'recorded verbatim': 'ghi nguyên văn', 'Guide: run': 'Để hướng dẫn, chạy', 'to give the agent guidance on': 'để hướng dẫn tác nhân về',
    'No owner guidance recorded.': 'Chưa ghi hướng dẫn của chủ dự án.',
    'Future obligation. Finish dependencies and reach the relevant phase first.': 'Trách nhiệm trong tương lai. Cần hoàn thành phụ thuộc và tới đúng giai đoạn trước.',
    'Affected work:': 'Công việc bị ảnh hưởng:', 'Owner authority': 'Thẩm quyền chủ dự án',
    'Review acceptance and decisions:': 'Xem tiêu chí nghiệm thu và quyết định:',
    'The contract is met; owner verification is required.': 'Đã đạt tiêu chí nghiệm thu; cần chủ dự án xác minh.',
    "The contract is not yet met; the owner's decision is needed.": 'Chưa đạt tiêu chí nghiệm thu; cần chủ dự án quyết định.',
    'Owner decision awaits dependencies or its phase.': 'Quyết định của chủ dự án đang chờ phụ thuộc hoặc đúng giai đoạn.',
    'Owner verification awaits agent reconciliation.': 'Xác minh của chủ dự án đang chờ tác nhân cập nhật.',
    'Inspect prerequisites': 'Xem điều kiện tiên quyết', 'Run owner command': 'Chạy lệnh của chủ dự án',
    'Affected record:': 'Hồ sơ bị ảnh hưởng:', 'Resolve': 'Xử lý', 'Verify': 'Xác minh',
    'Verified by': 'Được xác minh bởi', 'waiting for the agent to record HUMAN_VERIFIED.': 'chờ tác nhân ghi nhận trạng thái Chủ dự án đã xác minh.',
    'I verified': 'Tôi đã xác minh', 'What you verified on': 'Nội dung bạn đã xác minh về',
    'What you checked, recorded verbatim': 'Nội dung bạn đã kiểm tra, ghi nguyên văn',
    'Verify: run': 'Để xác minh, chạy', 'or': 'hoặc', 'at a terminal.': 'tại cửa sổ dòng lệnh.',
    'Recording as GitHub user': 'Ghi phản hồi bằng tài khoản GitHub', 'No GitHub login: run': 'Chưa đăng nhập GitHub: chạy',
    'then reload.': 'rồi tải lại.', 'Submit review': 'Gửi phản hồi', 'Answered, not yet submitted': 'Đã trả lời, chưa gửi',
    'Needs work outside this page': 'Cần xử lý bên ngoài trang này', 'Nothing here takes an answer': 'Không có mục cần phản hồi tại đây',
    'still needs a response': 'mục vẫn cần phản hồi', 'still need a response': 'mục vẫn cần phản hồi',
    'needs work outside this page': 'mục cần xử lý bên ngoài trang này', 'need work outside this page': 'mục cần xử lý bên ngoài trang này',
    'answered. Submit to record them.': 'mục đã trả lời. Gửi để ghi nhận.',
    'Nothing to record: open a card to confirm it, or write feedback.': 'Chưa có phản hồi để ghi. Hãy mở thẻ để xác nhận hoặc viết góp ý.',
    'write your feedback, or choose OK': 'hãy viết góp ý hoặc chọn Đồng ý', 'Recorded': 'Đã ghi', 'Reloading…': 'Đang tải lại…',
    'Evidence and governance': 'Bằng chứng và quản trị', 'Recorded evidence, decisions and history. No events are inferred.': 'Bằng chứng, quyết định và lịch sử đã ghi. Không suy diễn thêm sự kiện.',
    'Gates': 'Điều kiện chuyển giai đoạn', 'Technical debt': 'Nợ kỹ thuật', 'Decisions': 'Quyết định',
    'Architecture decisions': 'Quyết định kiến trúc', 'Filter decisions': 'Lọc quyết định',
    'Acceptance criteria and evidence': 'Tiêu chí nghiệm thu và bằng chứng', 'No acceptance criteria recorded.': 'Chưa ghi tiêu chí nghiệm thu.',
    'Task records and implementation evidence': 'Hồ sơ công việc và bằng chứng triển khai',
    'Execution diagnostics': 'Chẩn đoán thực hiện', 'Obstacles': 'Trở ngại', 'Owner guidance': 'Hướng dẫn của chủ dự án',
    'Responses and reconciliation history': 'Phản hồi và lịch sử cập nhật', 'Journal history': 'Lịch sử nhật ký',
    'No responses recorded.': 'Chưa ghi phản hồi.', 'No journal entries recorded.': 'Chưa có mục nhật ký.',
    'No decisions recorded.': 'Chưa ghi quyết định.', 'Supersedes': 'Thay thế', 'Superseded by': 'Được thay thế bởi',
    'Affects': 'Ảnh hưởng', 'Inferred from': 'Suy ra từ', 'nothing cited': 'chưa dẫn nguồn',
    'Task details': 'Chi tiết công việc', 'Dependencies': 'Phụ thuộc', 'Blocks': 'Chặn',
    'Acceptance': 'Nghiệm thu', 'Full evidence': 'Bằng chứng đầy đủ', 'Open task record in Audit': 'Mở hồ sơ công việc trong mục Kiểm tra',
    'Inherited invariants': 'Bất biến kế thừa', 'External blockers · project operations': 'Nguyên nhân chặn bên ngoài · vận hành dự án',
    'Evidence': 'Bằng chứng', 'Operational events': 'Sự kiện vận hành', 'Schedule': 'Lịch trình', 'Source': 'Nguồn',
    'No criteria recorded.': 'Chưa ghi tiêu chí.', 'Nothing downstream': 'Không có công việc phía sau',
    'None recorded': 'Chưa ghi', 'none recorded': 'chưa ghi', 'Unscheduled': 'Chưa lên lịch', 'Start': 'Bắt đầu', 'End': 'Kết thúc', 'Estimate': 'Ước tính',
    'Claimed:': 'Nhận việc:', 'Implementation files:': 'Tệp triển khai:', 'Implementation symbols:': 'Ký hiệu triển khai:',
    'No schedule recorded': 'Chưa ghi lịch trình', 'Assumptions': 'Giả định', 'Contract evidence:': 'Bằng chứng nghiệm thu:',
    'No evidence recorded': 'Chưa ghi bằng chứng', 'Source record missing': 'Thiếu hồ sơ nguồn',
    'Execution tasks only. Validation strength records review, not testing: UNTESTED means no review was recorded, even when criteria hold TEST or RUNTIME evidence. Completion is separate.': 'Chỉ tính công việc thực hiện. Mức độ kiểm chứng phản ánh việc duyệt: Chưa duyệt nghĩa là chưa ghi nhận đánh giá, kể cả khi tiêu chí có bằng chứng TEST hoặc RUNTIME. Tiến độ hoàn thành được tính riêng.',
    'Operational trace': 'Dấu vết vận hành', 'Summary': 'Tổng quan', 'Active operations': 'Vận hành đang thực hiện',
    'Failures and warnings': 'Lỗi và cảnh báo', 'Retries': 'Lần thử lại', 'Timeline': 'Dòng thời gian', 'Filter timeline': 'Lọc dòng thời gian',
    'Operations maintains and inspects the environment execution happens in. It never counts as project progress, and it stays reviewable because it can explain why execution is blocked, failing, or wrong.': 'Vận hành duy trì và kiểm tra môi trường thực hiện. Hoạt động này không tính vào tiến độ dự án; dấu vết được giữ lại để giải thích nguyên nhân chặn, lỗi hoặc sai lệch.',
    'No retries recorded.': 'Chưa ghi lần thử lại.', 'No events recorded.': 'Chưa ghi sự kiện.',
    'No phases recorded.': 'Chưa ghi giai đoạn.', 'Nothing here.': 'Không có mục nào.',
    'No open work on the critical path.': 'Không có công việc chưa hoàn thành trên đường găng.',
    'Critical path · dependency order': 'Đường găng · thứ tự phụ thuộc', 'Phase flow · top to bottom': 'Luồng giai đoạn · từ trên xuống',
    'Gates → phase exits': 'Điều kiện → kết thúc giai đoạn',
    'Calendar Gantt · recorded schedules': 'Biểu đồ Gantt · lịch đã ghi', 'scroll to explore': 'cuộn để xem thêm',
    'Views': 'Chế độ xem', 'Diagram views': 'Chế độ xem sơ đồ',
    'No task carries schedule metadata.': 'Chưa có công việc ghi lịch trình.', 'open tasks are unscheduled.': 'công việc chưa hoàn thành chưa có lịch.',
    'No drawable dates. Check the recorded start, end or duration in the Mermaid source.': 'Không có ngày hợp lệ để vẽ. Kiểm tra ngày bắt đầu, kết thúc hoặc thời lượng trong nguồn Mermaid.',
    'Bars use recorded starts and ends or durations. Unscheduled tasks have no calendar position. Exact metadata appears on every row.': 'Thanh biểu đồ dùng ngày bắt đầu, kết thúc hoặc thời lượng đã ghi. Công việc chưa có lịch không được đặt lên trục thời gian. Mỗi hàng hiển thị dữ liệu gốc.',
    'Invalid or unsupported schedule; no bar drawn': 'Lịch không hợp lệ hoặc chưa hỗ trợ; không vẽ thanh',
    'unscheduled tasks not shown. No dates or durations are inferred.': 'công việc chưa có lịch không được hiển thị. Không suy diễn ngày hoặc thời lượng.',
    'unscheduled task not shown. No dates or durations are inferred.': 'công việc chưa có lịch không được hiển thị. Không suy diễn ngày hoặc thời lượng.',
    'duration': 'thời lượng', 'Diagram source': 'Nguồn sơ đồ', 'Mermaid source': 'Nguồn Mermaid',
    'project state': 'trạng thái dự án', 'execution tasks done': 'công việc thực hiện hoàn thành', 'compiled from': 'tổng hợp từ',
    'Generated by': 'Được tạo bằng', 'This page is derived and read-only: it reports authority and cannot change it. Edit': 'Trang này được tổng hợp và chỉ để xem. Để thay đổi nội dung, hãy sửa',
    'and compile again.': 'và tổng hợp lại.',
    'Exit authority for': 'Thẩm quyền kết thúc', 'execution tasks open': 'công việc thực hiện chưa hoàn thành',
    'exit criteria unmet': 'tiêu chí kết thúc chưa đạt', 'holds up': 'đang chặn', 'trace': 'dấu vết',
    'phase exit awaits gate evidence': 'kết thúc giai đoạn đang chờ bằng chứng đạt điều kiện',
    'exit authority': 'thẩm quyền kết thúc', 'exit waits on': 'kết thúc đang chờ',
    'owner': 'chủ dự án', 'agent': 'tác nhân', 'current': 'hiện tại', 'active': 'đang hoạt động',
    'downstream tasks': 'công việc phía sau', 'downstream': 'công việc phía sau',
    'tasks': 'công việc', 'task': 'công việc', 'modules': 'mô-đun', 'module': 'mô-đun',
    'assumptions': 'giả định', 'assumption': 'giả định', 'decisions': 'quyết định', 'decision': 'quyết định',
    'events': 'sự kiện', 'event': 'sự kiện', 'done': 'hoàn thành', 'of': 'trên',
    'All': 'Tất cả', 'all': 'tất cả', 'None': 'Không có', 'none': 'không có',
    'not recorded': 'chưa ghi', 'not stated': 'chưa nêu', 'reconstructed': 'tái dựng',
}
_VI.update({
    'Tool calls': 'Lượt gọi công cụ', 'Mini-actions': 'Thao tác nhỏ', 'Changes and mutations': 'Thay đổi dữ liệu',
    'No tool calls recorded.': 'Chưa ghi lượt gọi công cụ.', 'No mini-actions recorded.': 'Chưa ghi thao tác nhỏ.',
    'No changes and mutations recorded.': 'Chưa ghi thay đổi dữ liệu.', 'No failed events recorded.': 'Chưa ghi sự kiện lỗi.',
    'No open operations tasks.': 'Không có công việc vận hành chưa hoàn thành.',
    'No open technical debt recorded.': 'Chưa ghi nợ kỹ thuật còn tồn tại.',
    'No operational events are recorded. Tool calls, mini-actions, failures, retries and mutations appear here once agents append them to': 'Chưa ghi sự kiện vận hành. Lượt gọi công cụ, thao tác nhỏ, lỗi, lần thử lại và thay đổi dữ liệu sẽ hiện ở đây khi tác nhân ghi vào',
    'nothing is reconstructed from the journal.': 'không tái dựng sự kiện từ nhật ký.',
    'No tasks yet.': 'Chưa có công việc.', 'Product thesis': 'Luận đề sản phẩm', 'Detail:': 'Chi tiết:',
    'No product thesis authored in THESIS.md.': 'Chưa viết luận đề sản phẩm trong THESIS.md.',
    'Legacy tasks with no module': 'Công việc cũ chưa có mô-đun', 'Operations holding up execution': 'Vận hành đang chặn thực hiện',
    'To unblock:': 'Để gỡ chặn:', 'Who acts:': 'Người xử lý:', 'Gate evidence →': 'Bằng chứng đạt điều kiện →',
    'Calendar Gantt': 'Biểu đồ Gantt', 'graph': 'sơ đồ',
    'Select a bar or legend entry to filter every chart, table, and the Needs you panel; select it again to remove it. Bars split by status: done, in progress, blocked, to do.': 'Chọn thanh hoặc chú giải để lọc các biểu đồ, bảng và mục Việc cần bạn quyết; chọn lại để bỏ lọc. Thanh được chia theo trạng thái: hoàn thành, đang làm, bị chặn, chưa làm.',
    'task carries real schedule metadata;': 'công việc có lịch trình đã ghi;', 'tasks carry real schedule metadata;': 'công việc có lịch trình đã ghi;',
    'is unscheduled. Dependency ordering is shown separately from calendar dates, and no duration is inferred.': 'công việc chưa có lịch. Thứ tự phụ thuộc được hiển thị riêng với ngày lịch; không suy diễn thời lượng.',
    'are unscheduled. Dependency ordering is shown separately from calendar dates, and no duration is inferred.': 'công việc chưa có lịch. Thứ tự phụ thuộc được hiển thị riêng với ngày lịch; không suy diễn thời lượng.',
    'open operations tasks.': 'công việc vận hành chưa hoàn thành.', 'recorded': 'đã ghi', 'via': 'qua', 'on': 'về',
    'DEPENDENCY_BLOCKER': 'Chờ phụ thuộc', 'GATE_BLOCKER': 'Chưa đạt điều kiện', 'PHASE_BLOCKER': 'Chờ giai đoạn',
    'HUMAN_BLOCKER': 'Chờ người quyết định', 'EXTERNAL_BLOCKER': 'Chặn từ bên ngoài', 'FAILURE': 'Lỗi',
    'VALIDATION_GAP': 'Thiếu kiểm chứng', 'EVIDENCE_GAP': 'Thiếu bằng chứng',
    'TEST': 'Kiểm thử', 'RUNTIME': 'Chạy thực tế', 'INSPECTION': 'Kiểm tra',
    'Evidence recorded, review missing': 'Đã ghi bằng chứng, chưa duyệt',
    'No exercised evidence, no review': 'Chưa có bằng chứng thực thi, chưa duyệt',
    'No open execution work.': 'Không có công việc thực hiện chưa hoàn thành.',
    'Execution failures': 'Lỗi thực hiện', 'failed criteria': 'tiêu chí không đạt',
    'related operational evidence:': 'bằng chứng vận hành liên quan:', 'no operational evidence recorded': 'chưa ghi bằng chứng vận hành',
    'external blocker': 'nguyên nhân chặn bên ngoài', 'No gates recorded.': 'Chưa ghi điều kiện chuyển giai đoạn.',
    'open verifier': 'công việc xác minh chưa hoàn thành', 'Resolved or invalidated': 'Đã xử lý hoặc không còn hiệu lực',
    'introduced by': 'phát sinh từ', 'repaid by': 'được xử lý bởi', 'trigger:': 'Điều kiện kích hoạt:', 'exit:': 'Điều kiện kết thúc:',
    'trigger not reached': 'chưa đến điều kiện kích hoạt', 'trigger approaching': 'sắp đến điều kiện kích hoạt', 'trigger reached': 'đã đến điều kiện kích hoạt',
    'RESOLVED': 'Đã xử lý', 'INVALIDATED': 'Không còn hiệu lực', 'SCHEDULED': 'Đã lên lịch',
    'cannot exit while': 'chưa thể kết thúc khi', 'is red': 'chưa đạt', 'has': 'có',
    'unfinished execution tasks': 'công việc thực hiện chưa hoàn thành', 'waits on': 'đang chờ',
    'finish': 'hoàn thành', 'open tasks': 'công việc chưa hoàn thành', 'record the evidence that turns': 'ghi bằng chứng để xác nhận',
    'green': 'đạt', 'blocks': 'chặn', 'exit': 'kết thúc', 'Gate': 'Điều kiện',
    'task': 'công việc', 'in': 'trong', 'tool': 'công cụ', 'target': 'đối tượng',
    'artifact': 'sản phẩm', 'retry of': 'thử lại từ', 'under': 'thuộc', 'affects': 'ảnh hưởng', 'evidence': 'bằng chứng',
    'unresolved': 'chưa xử lý', 'success': 'thành công', 'failure': 'thất bại', 'warning': 'cảnh báo',
    'unknown': 'chưa rõ', 'tool-call': 'gọi công cụ', 'command': 'lệnh', 'action': 'thao tác', 'mutation': 'thay đổi dữ liệu',
    'CONFIRM': 'Xác nhận', 'REVISE': 'Sửa lại', 'REJECT': 'Bác bỏ', 'GUIDE': 'Hướng dẫn', 'VERIFY': 'Xác minh',
    'Decide': 'Quyết định', 'Assumption': 'Giả định', 'Response': 'Phản hồi', 'Journal': 'Nhật ký', 'Criterion': 'Tiêu chí',
    'unfinished': 'chưa hoàn thành', 'Show': 'Hiện thêm', 'details': 'chi tiết', 'from': 'từ',
    'No review recorded for this task.': 'Chưa ghi nhận đánh giá công việc này.',
    'cannot complete while': 'chưa thể hoàn thành khi', 'criteria are unmet': 'tiêu chí chưa đạt',
    'record passing evidence for': 'ghi bằng chứng đạt cho', 'the owner finishes': 'chủ dự án hoàn thành',
    'requires a human owner verification.': 'cần chủ dự án trực tiếp xác minh.', 'claimed': 'nhận việc',
    'Owner action:': 'Việc chủ dự án cần xử lý:', 'validation': 'kiểm chứng',
    'needs a VERIFY from a named owner': 'cần phản hồi VERIFY từ chủ dự án đã được khai báo',
    'requires a human (owner) verification.': 'cần chủ dự án trực tiếp xác minh.',
    'No owner declaration for this task.': 'Chưa khai báo chủ dự án cho công việc này.',
    'No schedule for this task.': 'Chưa có lịch cho công việc này.',
    'PLANNED': 'Dự kiến', 'MANUAL': 'Thủ công', 'ACCEPTANCE_BLOCKER': 'Chưa đạt nghiệm thu',
    'Needs your review': 'Cần bạn duyệt', 'Needs you': 'Việc cần bạn quyết',
    'Waiting for the agent': 'Đang chờ tác nhân', 'Nothing waits for the agent.': 'Không có việc chờ tác nhân.',
    'Nothing waits for your review.': 'Không có việc chờ bạn duyệt.', 'Recently changed': 'Thay đổi gần đây',
    'Settled': 'Đã xử lý', 'Nothing settled yet.': 'Chưa có mục đã xử lý.',
    'An assumption holds no authority; the records it is applied in do.': 'Giả định không có thẩm quyền; thẩm quyền thuộc về hồ sơ áp dụng giả định.',
    'Access rules an agent assumed. Review these first.': 'Quy tắc truy cập tác nhân đã giả định. Hãy duyệt những mục này trước.',
    'HIGH first, then those resting on finished or critical-path work, then the current phase.': 'Ưu tiên mức Cao, rồi đến giả định của công việc đã xong hoặc trên đường găng, sau đó là giai đoạn hiện tại.',
    'open, in the': 'mục chưa xử lý, trong', 'panel beside every tab.': 'bên cạnh mỗi thẻ.',
    'Only an owner named in': 'Chỉ chủ dự án có tên trong', 'can verify these. An agent never does, except under a grant of verify: DELEGATE_VERIFIED, shown apart.': 'mới được xác minh. Tác nhân không được làm thay, trừ khi được cấp quyền verify: khi đó là DELEGATE_VERIFIED, hiển thị riêng.',
    'No assumptions recorded. Agents record a provisional choice in': 'Chưa ghi giả định. Tác nhân ghi lựa chọn tạm thời vào',
    'before relying on it.': 'trước khi dựa vào lựa chọn đó.',
    'Work ahead of phase closure': 'Công việc đi trước việc kết thúc giai đoạn',
    'Search assumptions…': 'Tìm giả định…', 'Permissions': 'Quyền truy cập', 'Permission assumptions': 'Giả định về quyền truy cập',
    'Open assumptions': 'Giả định chưa xử lý', 'Responded, not yet reconciled': 'Đã phản hồi, chưa cập nhật',
    'Confirmed, revised, rejected, or withdrawn': 'Đã xác nhận, sửa, bác bỏ hoặc rút lại',
    'owner action:': 'việc chủ dự án cần xử lý:',
    'from the project root, run': 'từ thư mục gốc dự án, chạy', 'interactively (Windows:': 'ở chế độ tương tác (Windows:',
    "The active gh login must be named in an ADR's Owners field; establish that owner declaration first if missing. Only the owner may do this, never an agent.": 'Tài khoản gh đang đăng nhập phải có trong trường Owners của một ADR. Nếu chưa có, hãy khai báo chủ dự án trước. Chỉ chủ dự án được thực hiện, tác nhân không được làm thay.',
    "The active gh login must be named in an ACCEPTED ADR's Owners field; establish that owner declaration first if missing. Only the owner may do this, never an agent.": 'Tài khoản gh đang đăng nhập phải có trong trường Owners của một ADR đã chấp nhận. Nếu chưa có, hãy khai báo chủ dự án trước. Chỉ chủ dự án được thực hiện, tác nhân không được làm thay.',
    'Praukron: link needed': 'Praukron: cần liên kết đầy đủ', 'Open the full link': 'Mở liên kết đầy đủ',
    'This review page needs the link printed by': 'Trang duyệt cần liên kết được in ra bởi',
    'including its': 'bao gồm phần', 'part. The token keeps other pages on this machine from writing your answers.': 'trong liên kết. Mã này ngăn trang khác trên máy ghi phản hồi của bạn.',
    'refused': 'Yêu cầu bị từ chối', 'too large': 'Nội dung quá lớn',
    'No gates or phase exits recorded.': 'Chưa ghi điều kiện hoặc việc kết thúc giai đoạn.',
    'nothing recorded.': 'chưa ghi nội dung.',
    'Owner authority requires a human decision or verification.': 'Thẩm quyền của chủ dự án cần người trực tiếp quyết định hoặc xác minh.',
    'No events recorded for this task.': 'Chưa ghi sự kiện cho công việc này.',
    'declared': 'đã khai báo', 'phase': 'giai đoạn', 'exit-authority': 'thẩm quyền kết thúc', 'gate': 'điều kiện chuyển giai đoạn',
    'nothing to record': 'không có phản hồi để ghi', 'nothing was recorded:': 'chưa ghi phản hồi:',
    'another write is in progress; try again': 'đang có lượt ghi khác; hãy thử lại',
    'an interrupted archive was rolled back; try again': 'đã khôi phục thao tác lưu trữ bị gián đoạn; hãy thử lại',
    'is not a YYYY-MM-DD date': 'không phải ngày có dạng YYYY-MM-DD',
    'could not ask gh who is logged in:': 'không kiểm tra được tài khoản gh đang đăng nhập:',
    'is not one of': 'không thuộc các lựa chọn', 'the response to': 'phản hồi cho', 'has no text': 'chưa có nội dung',
    'VERIFY applies only to an Authority: owner task, not': 'VERIFY chỉ áp dụng cho công việc có Authority: owner, không áp dụng cho',
    'VERIFY is recorded only interactively: from': 'Chỉ ghi VERIFY qua thao tác trực tiếp từ',
    'at a terminal, never by an agent': 'tại cửa sổ dòng lệnh; tác nhân không được làm thay',
    'is not an assumption in ASSUMPTIONS.md': 'không phải giả định trong ASSUMPTIONS.md',
    'is neither an assumption nor a task': 'không phải giả định hoặc công việc',
    'is not a task in TASKS.md': 'không phải công việc trong TASKS.md',
    'applies to assumptions; a task takes GUIDE': 'áp dụng cho giả định; công việc nhận phản hồi GUIDE',
    'the GitHub CLI is not installed: a response records who gave it as the active': 'chưa cài GitHub CLI; phản hồi ghi nhận người gửi bằng tài khoản đang đăng nhập qua',
    'login (install gh and run': '(hãy cài gh và chạy',
    'no GitHub login: run': 'chưa đăng nhập GitHub: chạy',
    'a response records who gave it as the active': 'phản hồi ghi nhận người gửi bằng tài khoản đang đăng nhập qua',
    # Task-code references in the task list, task detail and Audit (SPEC §2.9).
    'Files': 'Tệp', 'Symbols': 'Ký hiệu',
    'Code references': 'Tham chiếu mã', 'Code artifacts': 'Các thành phần mã', 'Code sources': 'Các nguồn mã', 'Index': 'Chỉ mục', 'Code artifact': 'Thành phần mã',
    'Planned files': 'Tệp dự kiến', 'Planned symbols': 'Ký hiệu dự kiến',
    'Observed files': 'Tệp ghi nhận thực tế', 'Observed symbols': 'Ký hiệu ghi nhận thực tế',
    'Other references': 'Tham chiếu khác', 'Artifact': 'Thành phần', 'Relation': 'Quan hệ',
    'Authorization': 'Trạng thái cấp phép', 'Verification': 'Trạng thái xác minh', 'Revision': 'Phiên bản',
    'Provenance': 'Nguồn gốc', 'Also referenced by': 'Cũng được tham chiếu bởi',
    'Unresolved': 'Chưa xác định', 'Stale': 'Đã lỗi thời', 'Replaced by': 'Đã thay bằng', 'Withdrawn': 'Đã rút lại',
    'No file or symbol is referenced.': 'Không tham chiếu tệp hoặc ký hiệu nào.',
    # Planned scope compared with observed scope in the task detail (T-CIL-SCOPE-04).
    'Scope deviations': 'Sai lệch phạm vi', 'Records': 'Bản ghi',
    'Newly introduced artifact': 'Thành phần mới được tạo', 'Unplanned modification': 'Thay đổi ngoài kế hoạch',
    'Expected artifact not modified': 'Thành phần dự kiến chưa được thay đổi',
    'Unexpected deletion': 'Xóa ngoài dự kiến', 'Symbol-level scope deviation': 'Sai lệch phạm vi ở mức ký hiệu',
    'Unresolved attribution': 'Chưa xác định được công việc thực hiện',
    'Insufficient scope information': 'Không đủ thông tin phạm vi',
    'Potential indirect impact': 'Có thể ảnh hưởng gián tiếp', 'Violates': 'Vi phạm',
    'Observed artifacts not compared': 'Thành phần ghi nhận thực tế chưa được so sánh',
    'Planned artifacts not compared': 'Thành phần dự kiến chưa được so sánh',
    'Each file and symbol a task references, with its earlier paths, the tasks that reference it and their decisions.':
        'Mỗi tệp và ký hiệu được công việc tham chiếu, kèm đường dẫn trước đây, các công việc tham chiếu đến nó và quyết định của chúng.',
    'and {count} more': 'và {count} công việc khác',
    'Current path': 'Đường dẫn hiện tại', 'Was': 'Đường dẫn trước đây', 'No longer current': 'Không còn hiệu lực',
    # Agent authority (AUTHORITY.md): the list, its grants and the owner's two writes.
    'Agent authority': 'Quyền hạn của tác nhân',
    'What agents may do on your authority, each capability with its state, who set it and when. Only an owner switches one on or off, in person. A verification under a grant is DELEGATE_VERIFIED, never HUMAN_VERIFIED.':
        'Những gì tác nhân được làm nhân danh bạn: từng quyền, trạng thái, người đặt và thời điểm. Chỉ chủ dự án bật hoặc tắt một quyền, trực tiếp. Một lần xác minh theo quyền được cấp là DELEGATE_VERIFIED, không bao giờ là HUMAN_VERIFIED.',
    'Capability': 'Quyền', 'Details': 'Chi tiết', 'Set by': 'Người đặt', 'When': 'Thời điểm',
    'Policy': 'Chính sách', 'On': 'Bật', 'Off': 'Tắt', 'Default policy': 'Chính sách mặc định',
    'Reserved for the owner:': 'Dành cho chủ dự án:', 'Notify:': 'Thông báo:',
    'No grant recorded.': 'Chưa ghi quyền nào được cấp.',
    'In force': 'Đang hiệu lực', 'Not yet in force': 'Chưa có hiệu lực', 'Ended': 'Đã hết hạn', 'Revoked': 'Đã thu hồi',
    'Delegate': 'Tác nhân được ủy quyền', 'Whole project': 'Toàn bộ dự án',
    'No end: until revoked': 'Không có hạn: đến khi thu hồi', 'Until': 'Đến ngày', 'Revoked by': 'Thu hồi bởi',
    'Revoke': 'Thu hồi', 'Grant': 'Cấp quyền', 'Grant a capability': 'Cấp một quyền',
    'project, or T-…, M-…, P…': 'project, hoặc T-…, M-…, P…', 'the agent it is for': 'tác nhân được cấp',
    'Recorded under your GitHub login. Leave Until empty for a grant with no end; write project for the whole project.':
        'Ghi dưới tài khoản GitHub của bạn. Để trống Đến ngày nếu quyền không có hạn; ghi project cho toàn bộ dự án.',
    'To grant or revoke, run': 'Để cấp hoặc thu hồi, chạy', 'yourself at a terminal, or open': 'tại terminal, hoặc mở',
    'Verified by delegate': 'Đã xác minh bởi tác nhân được ủy quyền', 'on the authority of': 'nhân danh',
    'DELEGATE_VERIFIED, not verified by you in person.': 'DELEGATE_VERIFIED, không phải bạn trực tiếp xác minh.',
    'login': 'đăng nhập', 'Failed to fetch': 'Không kết nối được. Hãy mở lại liên kết từ máy chủ đang chạy.',
})
# The dashboard shell (T-DASH-SHELL-01, T-DASH-SHELL-02): the right panel, subtabs, lanes and keys.
_VI.update({
    '{now} can be answered now · {upcoming} upcoming': '{now} mục trả lời được ngay · {upcoming} mục sắp tới',
    '{count} entries, newest first.': '{count} mục, mới nhất trước.',
    '{count} older entries are in Audit.': '{count} mục cũ hơn nằm trong Kiểm tra.',
    '{done} of {tasks} tasks done': '{done} trên {tasks} công việc đã xong',
    'Blocks: {total} tasks · {direct} direct · {indirect} indirect':
        'Chặn: {total} công việc · {direct} trực tiếp · {indirect} gián tiếp',
    'Blocks: 1 task · {direct} direct · {indirect} indirect': 'Chặn: 1 công việc · {direct} trực tiếp · {indirect} gián tiếp',
    'Affected: {total} tasks · {direct} direct · {indirect} indirect':
        'Bị ảnh hưởng: {total} công việc · {direct} trực tiếp · {indirect} gián tiếp',
    'Affected: 1 task · {direct} direct · {indirect} indirect':
        'Bị ảnh hưởng: 1 công việc · {direct} trực tiếp · {indirect} gián tiếp',
    'Blocks: no task': 'Chặn: không công việc nào', 'Affected: no task': 'Bị ảnh hưởng: không công việc nào',
    'Waiting for you': 'Đang chờ bạn', 'Waiting for you:': 'Đang chờ bạn:', 'Now': 'Ngay',
    'Owner task': 'Việc của chủ dự án', 'Owner verification': 'Xác minh của chủ dự án',
    'Confirm or revise': 'Xác nhận hoặc sửa',
    'Owner-held task: only the owner can close it.': 'Việc do chủ dự án giữ: chỉ chủ dự án đóng được.',
    "Done, but the owner's verification is not recorded.": 'Đã xong, nhưng chưa ghi xác minh của chủ dự án.',
    'Open assumption: agents rely on it until the owner confirms or revises it.':
        'Giả định đang mở: agent dựa vào nó đến khi chủ dự án xác nhận hoặc sửa.',
    'Pending decisions: not recorded': 'Quyết định đang chờ: dự án không ghi',
    'Requests for delegation: not recorded': 'Yêu cầu ủy quyền: dự án không ghi',
    'Escalations: not recorded': 'Chuyển cấp: dự án không ghi',
    'Left out, because a verify grant in force lets a delegate settle them:':
        'Không tính, vì một quyền verify đang hiệu lực cho phép người được ủy quyền xử lý:',
    'Phase exit:': 'Lối ra giai đoạn:', 'Since': 'Từ', 'Since: not recorded': 'Từ: chưa ghi',
    'first journal mention': 'lần đầu nhắc trong nhật ký', 'date recorded': 'ngày đã ghi',
    'Show only these and what they block': 'Chỉ hiện các mục này và những gì chúng chặn',
    'Hide panel': 'Ẩn khung', 'Show the panel': 'Hiện khung',
    'Hide the side panel (s)': 'Ẩn khung bên (s)', 'Show the side panel (s)': 'Hiện khung bên (s)',
    'Right panel': 'Khung bên phải',
    'Map': 'Bản đồ', 'List': 'Danh sách', 'Operations': 'Vận hành', 'Agent permissions': 'Quyền hạn của agent',
    'Work views': 'Các dạng xem Công việc', 'Review views': 'Các dạng xem Duyệt', 'Audit views': 'Các dạng xem Kiểm tra',
    'Kind of map': 'Loại bản đồ',
    'Nothing recorded waits for you.': 'Không có mục đã ghi nào đang chờ bạn.',
    'Everything recorded that needs the owner. Select a row for its record.':
        'Mọi mục đã ghi cần chủ dự án. Chọn một hàng để xem bản ghi.',
    'Item': 'Mục', 'Action': 'Hành động', 'Why': 'Lý do', 'Waits on': 'Chờ', 'Nothing': 'Không có',
    'Blocks or affects': 'Chặn hoặc ảnh hưởng', 'Severity': 'Mức độ', 'Code': 'Mã lỗi', 'Where': 'Vị trí',
    'Message': 'Thông điệp', 'Validation reports no finding.': 'Kiểm định không báo phát hiện nào.',
    'No journal entries recorded.': 'Chưa ghi mục nhật ký nào.',
    'This list only reads AUTHORITY.md. The owner grants and revokes in person, at a terminal or in Review on the served page.':
        'Danh sách này chỉ đọc AUTHORITY.md. Chủ dự án tự cấp và thu hồi quyền, tại terminal hoặc trong Duyệt trên trang được phục vụ.',
    'No AUTHORITY.md in this chronicle: no grant is recorded.': 'Chronicle này không có AUTHORITY.md: chưa ghi quyền nào.',
    'AUTHORITY.md records no grant.': 'AUTHORITY.md không ghi quyền nào.',
    'Granted by': 'Cấp bởi', 'Date': 'Ngày', 'Whole project': 'Toàn dự án', 'No end': 'Không hạn',
    'Delegated verifications': 'Xác minh được ủy quyền',
    'DELEGATE_VERIFIED, shown apart from HUMAN_VERIFIED.': 'DELEGATE_VERIFIED, hiển thị tách khỏi HUMAN_VERIFIED.',
    'delegate': 'người được ủy quyền', 'on the authority of': 'thay mặt',
    'Review queue': 'Hàng đợi duyệt', 'Agent grants': 'Quyền của agent', 'Text view': 'Dạng văn bản',
    'Relations': 'Quan hệ',
    'Resize the side panel': 'Đổi cỡ khung bên',
    'Keep hidden on select': 'Giữ ẩn khi chọn', 'Details': 'Chi tiết', 'Nothing selected': 'Chưa chọn gì',
    'Select a node, a waiting item or a row. Its record shows here.':
        'Chọn một nút, một mục đang chờ hoặc một hàng. Bản ghi của nó hiện ở đây.',
    'Skip to the text view': 'Chuyển đến dạng văn bản',
    'rows: every task, decision and assumption the lanes draw, under the same filters. Select a row with Enter.':
        'hàng: mọi công việc, quyết định và giả định mà các làn vẽ, theo cùng bộ lọc. Chọn một hàng bằng Enter.',
    'Id': 'Mã số', 'Leads to': 'Dẫn đến', 'Depends on': 'Phụ thuộc vào', 'Waiting': 'Đang chờ',
    'Every line the graph draws, as a sentence.': 'Mọi đường đồ thị vẽ, viết thành câu.',
    'Lanes': 'Làn', 'Lanes graph': 'Đồ thị làn', 'Governs lines': 'Đường chi phối', 'Whole chain': 'Cả chuỗi',
    'Fit all': 'Vừa khung tất cả', 'Fit the whole graph (0)': 'Thu cả đồ thị vào khung (0)',
    'Current phase': 'Giai đoạn hiện tại', 'Legend': 'Chú giải',
    'Arrow keys move the selection: left to a dependency, right to what it unblocks, up and down within its module. Enter opens the record. Escape clears it. The text view in Audit, under Records, lists the same content.':
        'Phím mũi tên di chuyển lựa chọn: trái đến một phụ thuộc, phải đến việc nó mở khóa, lên và xuống trong cùng module. Enter mở bản ghi. Escape bỏ chọn. Dạng văn bản trong Kiểm tra, mục Bản ghi, liệt kê cùng nội dung.',
    'Done: filled circle': 'Xong: hình tròn đặc', 'To do: ring': 'Cần làm: vòng tròn',
    'In progress: ring with a dot': 'Đang làm: vòng tròn có chấm', 'Ready: thick ring': 'Sẵn sàng: vòng tròn dày',
    'Blocked: cross': 'Bị chặn: dấu chéo', 'Withdrawn by a decision: faint dashed ring': 'Đã rút lại theo một quyết định: vòng nét đứt mờ',
    'Waiting for you: diamond and !': 'Đang chờ bạn: hình thoi và !',
    'Decision: square': 'Quyết định: hình vuông', 'Assumption: triangle': 'Giả định: tam giác',
    'Arrow from A to B: B depends on A': 'Mũi tên từ A đến B: B phụ thuộc A',
    'Dashed: governs; dotted: relied on': 'Nét đứt: chi phối; nét chấm: được dựa vào',
    'H or D beside a task: HUMAN_VERIFIED or DELEGATE_VERIFIED':
        'H hoặc D cạnh công việc: HUMAN_VERIFIED hoặc DELEGATE_VERIFIED',
    'Keys': 'Phím tắt', 'Focus': 'Tập trung', 'Show panels': 'Hiện các khung', 'Search': 'Tìm kiếm',
    'Hide the right panel so the page fills the screen, or bring it back (f)':
        'Ẩn khung bên phải để trang chiếm màn hình, hoặc hiện lại (f)',
    'Work: the lanes view': 'Công việc: dạng làn',
    'To a dependency, or to what the task unblocks': 'Đến một phụ thuộc, hoặc đến việc nó mở khóa',
    'Previous or next in the same module': 'Mục trước hoặc sau trong cùng module',
    'Open the record in the Details tab': 'Mở bản ghi trong thẻ Chi tiết', 'Clear the selection': 'Bỏ chọn',
    'Hide or show the right panel; its waiting count stays on the handle':
        'Ẩn hoặc hiện khung bên phải; số mục đang chờ vẫn hiện trên tay nắm',
    'Open the Waiting for you tab of the right panel': 'Mở thẻ Đang chờ bạn của khung bên phải',
    'Focus: hide the right panel; press again to bring it back': 'Tập trung: ẩn khung bên phải; nhấn lần nữa để hiện lại',
    'Next item waiting for you': 'Mục kế tiếp đang chờ bạn', 'Zoom in, out, fit': 'Phóng to, thu nhỏ, vừa khung',
    'This list': 'Danh sách này',
    'Keys work outside text fields. Panel visibility, sizes, the workspace and the view are remembered in this browser; without storage the page starts with its defaults.':
        'Phím tắt hoạt động ngoài ô nhập chữ. Trạng thái hiện, kích thước khung, không gian làm việc và dạng xem được nhớ trong trình duyệt này; không có bộ nhớ, trang mở với mặc định.',
    # The force view (T-DASH-FORCE-01).
    'Work graph': 'Đồ thị công việc', 'View': 'Dạng xem', 'Force': 'Lực', 'Force graph': 'Đồ thị lực',
    'Lanes: phases, modules and dependency order, to work (1)':
        'Làn: giai đoạn, mô-đun và thứ tự phụ thuộc, để làm việc (1)',
    'Force: tasks clustered by module, to analyse relations (2)':
        'Lực: công việc gom theo mô-đun, để phân tích quan hệ (2)',
    'Laying out the graph…': 'Đang sắp xếp đồ thị…',
    "Force: a named ring holds one module's tasks": 'Lực: một vòng có tên chứa các công việc của một mô-đun',
    'Work: the force view, tasks clustered by module': 'Công việc: dạng lực, công việc gom theo mô-đun',
    'Force view: tasks clustered by module.': 'Dạng lực: công việc gom theo mô-đun.', 'Lanes view.': 'Dạng làn.',
    # The 3D view (T-DASH-3D-01).
    '3D view': 'Dạng 3D', '3D graph': 'Đồ thị 3D',
    '3D: the project in space, to explore (3)': '3D: dự án trong không gian, để khám phá (3)',
    'Work: the 3D view, to explore': 'Công việc: dạng 3D, để khám phá',
    '3D: pause or resume the turn': '3D: tạm dừng hoặc tiếp tục xoay',
    '3D: turn on two axes or on one': '3D: xoay theo hai trục hoặc một trục',
    '3D: turn slower or faster': '3D: xoay chậm hơn hoặc nhanh hơn',
    '3D: move the view across the screen; drag to orbit': '3D: dời khung nhìn trên màn hình; kéo để xoay quanh',
    'Pause': 'Tạm dừng', 'Turn': 'Xoay', 'Two axes': 'Hai trục', 'One axis': 'Một trục', 'Whole view': 'Toàn cảnh',
    'Slower': 'Chậm hơn', 'Faster': 'Nhanh hơn', 'Slower ([)': 'Chậm hơn ([)', 'Faster (])': 'Nhanh hơn (])',
    'Pause or resume the turn (p)': 'Tạm dừng hoặc tiếp tục xoay (p)',
    'Turn on two axes or on one (m)': 'Xoay theo hai trục hoặc một trục (m)',
    'The whole scene (0)': 'Toàn bộ cảnh (0)',
    '1 turn in 60 s': '1 vòng trong 60 giây',
    'Move toward a node': 'Tiến về nút',
    'Move the view toward a node the pointer rests on': 'Đưa khung nhìn tiến về nút mà con trỏ dừng trên đó',
    'Reduced motion: the scene does not turn by itself, and the view does not move by itself.':
        'Giảm chuyển động: cảnh không tự xoay và khung nhìn không tự di chuyển.',
    'Laying out the scene…': 'Đang sắp xếp cảnh…', 'Still: no frames drawn.': 'Đứng yên: không vẽ khung hình nào.',
    'Turning.': 'Đang xoay.', 'Turn paused.': 'Đã tạm dừng xoay.',
    'Turn: one axis, about the vertical.': 'Xoay: một trục, quanh trục đứng.',
    'Turn: two axes, one tilt turn for every two vertical turns.': 'Xoay: hai trục, một vòng nghiêng cho mỗi hai vòng đứng.',
    'The view moves toward a node the pointer rests on.': 'Khung nhìn tiến về nút mà con trỏ dừng trên đó.',
    'The view stays put when the pointer rests on a node.': 'Khung nhìn đứng yên khi con trỏ dừng trên một nút.',
    # Written by the page's script.
    'Show in the graph': 'Hiện trên đồ thị', 'Open the full record': 'Mở toàn bộ bản ghi', 'Selected': 'Đã chọn',
    'Selection cleared.': 'Đã bỏ chọn.', 'Panels back.': 'Các khung đã hiện lại.',
    'Right panel shown.': 'Đã hiện khung bên phải.',
    'Right panel hidden. Its waiting count stays on the handle.': 'Đã ẩn khung bên phải. Số mục đang chờ vẫn hiện trên tay nắm.',
    'Focus: the right panel is hidden. The waiting count stays on its handle. Press f to bring it back.':
        'Tập trung: khung bên phải đã ẩn. Số mục đang chờ vẫn hiện trên tay nắm. Nhấn f để hiện lại.',
    'The right panel stays hidden when you select.': 'Khung bên phải vẫn ẩn khi bạn chọn.',
    'Selecting shows the right panel.': 'Khi chọn, khung bên phải sẽ hiện.',
    'Waits on:': 'Chờ:', 'Waits on nothing: it can be answered now.': 'Không chờ gì: có thể trả lời ngay.',
    'Lineage': 'Dòng dõi', 'Governs': 'Chi phối', 'Relied on by': 'Được dựa vào bởi', 'Basis': 'Cơ sở',
    'Decision': 'Quyết định', 'No delegated response names a grant.': 'Không phản hồi ủy quyền nào nêu tên một quyền.',
    "not HUMAN_VERIFIED: a delegate verified it on the owner’s authority.":
        'không phải HUMAN_VERIFIED: người được ủy quyền đã xác minh thay mặt chủ dự án.',
    'Decisions, placed under the tasks they govern': 'Quyết định, đặt dưới các công việc chúng chi phối',
    'Assumptions, placed under the tasks that rely on them': 'Giả định, đặt dưới các công việc dựa vào chúng',
    'Every line the graph draws under the filters:': 'Mọi đường đồ thị vẽ theo bộ lọc:',
    "The lines of the selection’s chain, as the graph highlights them:": 'Các đường của chuỗi đang chọn, như đồ thị tô sáng:',
    'depends on': 'phụ thuộc vào', 'governs': 'chi phối', 'is relied on by': 'được dựa vào bởi',
})
CATALOGUES = {
    'en': {'name': 'English', 'dateOrder': 'ymd', 'messages': {key: key for key in _VI}},
    'vi': {'name': 'Tiếng Việt', 'dateOrder': 'dmy', 'messages': _VI},
}


# Interface copy that only a page showing a map uses. It joins the page's
# catalogue only on such a page, so a page without maps stays byte-identical.
_MAP_VI = {
    'Map destination': 'Đích của bản đồ',
    'Map notes': 'Ghi chú của bản đồ',
    'Not yet specified': 'Chưa xác định',
    'Map frontier': 'Biên của bản đồ',
    'Resolved tickets': 'Phiếu đã giải quyết',
    'Out of scope': 'Ngoài phạm vi',
    'No ticket here.': 'Không có phiếu nào.',
    'Grilling tickets waiting for your answer': 'Phiếu chất vấn chờ bạn trả lời',
    'A grilling ticket closes only on your own answer, typed at a terminal.':
        'Phiếu chất vấn chỉ đóng khi chính bạn trả lời, gõ tại terminal.',
    'Answer at a terminal': 'Trả lời tại terminal',
}
MAP_CATALOGUES = {'en': {key: key for key in _MAP_VI}, 'vi': _MAP_VI}

# Interface copy of the architecture map. Like the map copy above, it joins a
# page's catalogue only on a page that shows the architecture map.
_ARCHITECTURE_VI = {
    'Architecture map': 'Bản đồ kiến trúc',
    'Layers recorded by the project': 'Các tầng do dự án ghi lại',
    'Layers derived from imports': 'Các tầng suy ra từ các lệnh import',
    'No graph index: the map has no code.': 'Không có chỉ mục đồ thị: bản đồ không có mã.',
    'Derived from the graph index, never authority. A dependency against the order is a finding to read, '
    'not a verdict.': 'Suy ra từ chỉ mục đồ thị, không bao giờ là nguồn thẩm quyền. Một phụ thuộc ngược thứ tự '
                      'là một phát hiện để đọc, không phải một phán quyết.',
    'Unassigned': 'Chưa thuộc tầng nào',
    '{count} files': '{count} tệp',
    '{count} imports': '{count} lệnh import',
    'against the order': 'ngược thứ tự',
    'Dependencies between layers': 'Phụ thuộc giữa các tầng',
    'No dependency between layers.': 'Không có phụ thuộc nào giữa các tầng.',
    'Findings': 'Các phát hiện',
    'No finding.': 'Không có phát hiện nào.',
    'A lower layer depends on a higher one': 'Một tầng thấp phụ thuộc vào một tầng cao hơn',
    'A cycle between layers': 'Một vòng phụ thuộc giữa các tầng',
    'Layer {n}': 'Tầng {n}',
}
ARCHITECTURE_CATALOGUES = {'en': {key: key for key in _ARCHITECTURE_VI}, 'vi': _ARCHITECTURE_VI}


def catalogues(maps: bool = False, architecture: bool = False) -> dict:
    """The catalogues a page carries: with the map copy only when it shows a
    map, and the architecture copy only when it shows the architecture map."""
    if not maps and not architecture:
        return CATALOGUES
    extra = {code: {**(MAP_CATALOGUES[code] if maps else {}),
                    **(ARCHITECTURE_CATALOGUES[code] if architecture else {})} for code in CATALOGUES}
    return {code: {**catalog, 'messages': {**catalog['messages'], **extra[code]}}
            for code, catalog in CATALOGUES.items()}


def language(code: str | None) -> str:
    return code if code in CATALOGUES else 'en'


@lru_cache(maxsize=None)
def _messages(lang: str) -> dict:
    return catalogues(True, True)[language(lang)]['messages']


@lru_cache(maxsize=1)
def message_pattern():
    keys = sorted(_messages('en'), key=len, reverse=True)
    return re.compile(r'(?<![\w-])(?:' + '|'.join(message_expression(k) for k in keys) + r')(?![\w-])')


def message_expression(key):
    return re.sub(r'\\\{\w+\\\}', lambda m: r'\d+', re.escape(key).replace(r'\ ', r'\s+'))


@lru_cache(maxsize=1)
def count_templates():
    return [(key, re.compile(message_expression(key).replace(r'\d+', r'(\d+)')))
            for key in _messages('en') if re.search(r'\{\w+\}', key)]


def translated_message(source, lang):
    messages = _messages(lang)
    key = ' '.join(source.split())
    if key in messages:
        return messages[key]
    for template, pattern in count_templates():
        match = pattern.fullmatch(source)
        if match:
            values = dict(zip(re.findall(r'\{(\w+)\}', template), match.groups()))
            return messages[template].format_map(values)
    return source


def translate(source: str, lang: str) -> str:
    """Translate UI fragments while treating marked records as opaque."""
    parts = re.split('(' + START + '.*?' + END + r'|\{\w+\}|`[^`]*`)', source, flags=re.S)
    pattern = message_pattern()
    for i, part in enumerate(parts):
        if part.startswith((START, '`')) or re.fullmatch(r'\{\w+\}', part):
            parts[i] = unmark(part)
            continue
        if pattern:
            parts[i] = pattern.sub(lambda m: translated_message(m.group(), lang) if lang != 'en' else m.group(), part)
        if CATALOGUES[language(lang)]['dateOrder'] == 'dmy':
            parts[i] = re.sub(r'\b(\d{4})-(\d{2})-(\d{2})\b', r'\3/\2/\1', parts[i])
    return ''.join(parts)


class Localizer(HTMLParser):
    """Preserve markup and register text locations for the offline switcher."""

    def __init__(self, lang):
        super().__init__(convert_charrefs=False)
        self.lang = language(lang)
        self.output = []
        self.stack = []
        self.sources = []
        self.attributes = []
        self.pending = ''

    def flush(self):
        if not self.pending:
            return
        raw, self.pending = self.pending, ''
        source = html.unescape(raw)
        excluded = any(tag in {'script', 'style', 'code', 'pre'} for tag in self.stack)
        if excluded:
            self.output.append(unmark(raw))
            return
        if source.strip():
            self.sources.append(source)
        self.output.append(unmark(raw) if self.lang == 'en' else html.escape(translate(source, self.lang), quote=False))

    def handle_starttag(self, tag, attrs):
        self.flush()
        original = self.get_starttag_text()
        translated_attrs = {}
        # Keep source bytes except for localized attributes and prose markers.
        for name, value in attrs:
            if value is None:
                continue
            if name in {'aria-label', 'title', 'placeholder', 'data-agg-text'}:
                translated_attrs[name] = value
                translated = translate(value, self.lang)
                original = re.sub(r'(?<![\w-])(' + re.escape(name) + r'\s*=\s*)([\"\'])(.*?)\2',
                                  lambda m: m[1] + m[2] + html.escape(translated, quote=True) + m[2], original, count=1)
        if translated_attrs:
            self.attributes.append(translated_attrs)
        self.output.append(unmark(original))
        if tag not in {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'param', 'source', 'track', 'wbr'}:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if self.stack and self.stack[-1] == tag:
            self.stack.pop()

    def handle_endtag(self, tag):
        self.flush()
        self.output.append('</' + tag + '>')
        if tag in self.stack:
            while self.stack:
                popped = self.stack.pop()
                if popped == tag:
                    break

    def handle_data(self, data):
        self.pending += data

    def handle_entityref(self, name):
        self.pending += '&' + name + ';'

    def handle_charref(self, name):
        self.pending += '&#' + name + ';'

    def handle_comment(self, data):
        self.flush()
        self.output.append('<!--' + data + '-->')

    def handle_decl(self, decl):
        self.flush()
        self.output.append('<!' + decl + '>')


def localize(page: str, lang: str, recorded: str | None = None, project: str = '',
             maps: bool = False, architecture: bool = False) -> str:
    parser = Localizer(lang)
    parser.feed(page)
    parser.flush()
    data = {'catalogues': catalogues(maps, architecture), 'texts': parser.sources, 'attributes': parser.attributes,
            'recorded': recorded, 'rendered': language(lang), 'storageKey': 'praukron-language:' + unmark(project)}
    island = json.dumps(data, ensure_ascii=True).replace('</', '<\\/')
    runtime = '<script type="application/json" id="i18n-data">' + island + '</script><script>' + SCRIPT + '</script>'
    return ''.join(parser.output).replace('<!--i18n-runtime-->', runtime)


def style() -> str:
    messages = {'empty': 'No task here matches the active filters.',
                'answered': 'Answered, not yet submitted', 'offpage': 'Needs work outside this page'}
    return '\n'.join(':root[lang="' + code + '"]{' + ''.join(
        '--ui-' + name + ':' + json.dumps(catalog['messages'][key], ensure_ascii=False) + ';'
        for name, key in messages.items()) + '}' for code, catalog in CATALOGUES.items())


SCRIPT = r"""
const I18N = JSON.parse(document.getElementById('i18n-data').textContent);
const languageControl = document.getElementById('dashboard-language');
let activeLanguage = I18N.rendered;
const textOrigins = new WeakMap(), attributeOrigins = new WeakMap();
const protectedText = value => '\ue000' + String(value == null ? '' : value).replace(/[\ue000\ue001]/g, '') + '\ue001';
const unmarkText = value => value.replace(/[\ue000\ue001]/g, '');
const escapePattern = value => value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const messageKeys = Object.keys(I18N.catalogues.en.messages).sort((a, b) => b.length - a.length);
const messageExpression = key => escapePattern(key).replace(/ /g, '\\s+').replace(/\\\{\w+\\\}/g, '\\d+');
const messagePattern = new RegExp('(?<![\\p{L}\\p{N}_-])(?:' + messageKeys.map(messageExpression).join('|') + ')(?![\\p{L}\\p{N}_-])', 'gu');
const countTemplates = messageKeys.filter(key => /\{\w+\}/.test(key)).map(key => ({key,
  pattern: new RegExp('^' + messageExpression(key).replace(/\\d\+/g, '(\\d+)') + '$')}));
function translatedMessage(source, catalog) {
  const key = source.replace(/\s+/g, ' ');
  if (Object.hasOwnProperty.call(catalog.messages, key)) return catalog.messages[key];
  for (const template of countTemplates) {
    const match = source.match(template.pattern);
    if (!match) continue;
    const names = [...template.key.matchAll(/\{(\w+)\}/g)].map(item => item[1]);
    const values = Object.fromEntries(names.map((name, index) => [name, match[index + 1]]));
    return catalog.messages[template.key].replace(/\{(\w+)\}/g, (_, name) => values[name]);
  }
  return source;
}
function translateUI(source, lang = activeLanguage) {
  const catalog = I18N.catalogues[lang] || I18N.catalogues.en;
  return String(source).split(/(\ue000[\s\S]*?\ue001|\{\w+\}|`[^`]*`)/).map(part => {
    if (part.startsWith('\ue000') || part.startsWith('`') || /^\{\w+\}$/.test(part)) return unmarkText(part);
    let text = part.replace(messagePattern, key => lang === 'en' ? key : translatedMessage(key, catalog));
    if (catalog.dateOrder === 'dmy') text = text.replace(/\b(\d{4})-(\d{2})-(\d{2})\b/g, '$3/$2/$1');
    return text;
  }).join('');
}
function uiNodes(root = document.body) {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const nodes = [];
  while (walker.nextNode()) {
    const node = walker.currentNode;
    // Text added after rendering, such as the out-of-date notice, carries
    // data-i18n-skip: it has no recorded source and must not shift the map.
    if (node.textContent.trim() && !node.parentElement.closest('script,style,code,pre,[data-i18n-skip]')) nodes.push(node);
  }
  return nodes;
}
// Include the document title; whitespace is deliberately not part of the map.
const initialNodes = uiNodes(document.documentElement);
initialNodes.forEach((node, index) => textOrigins.set(node, {source: I18N.texts[index], rendered: node.textContent}));
function uiSource(element) {
  return [...element.childNodes].map(node => {
    const entry = textOrigins.get(node);
    return entry && entry.rendered === node.textContent ? entry.source : node.textContent;
  }).join('');
}
function uiAttribute(element, name) {
  const entry = (attributeOrigins.get(element) || {})[name];
  return entry ? entry.source : element.getAttribute(name);
}
const attributeSelector = '[aria-label],[title],[placeholder],[data-agg-text]';
document.querySelectorAll(attributeSelector).forEach((node, index) => {
  const originals = I18N.attributes[index] || {};
  attributeOrigins.set(node, Object.fromEntries(Object.entries(originals).map(([name, source]) => [name, {source, rendered: node.getAttribute(name)}])));
});
function paintLanguage() {
  observer.disconnect();
  uiNodes(document.documentElement).forEach(node => {
    let entry = textOrigins.get(node);
    if (!entry || entry.rendered !== node.textContent) entry = {source: node.textContent};
    if (entry.source === undefined) entry.source = node.textContent;
    entry.rendered = translateUI(entry.source);
    if (node.textContent !== entry.rendered) node.textContent = entry.rendered;
    textOrigins.set(node, entry);
  });
  document.querySelectorAll(attributeSelector).forEach(node => {
    const entries = attributeOrigins.get(node) || {};
    ['aria-label', 'title', 'placeholder', 'data-agg-text'].forEach(name => {
      if (!node.hasAttribute(name)) return;
      let entry = entries[name];
      if (!entry || entry.rendered !== node.getAttribute(name)) entry = {source: node.getAttribute(name)};
      entry.rendered = translateUI(entry.source);
      if (node.getAttribute(name) !== entry.rendered) node.setAttribute(name, entry.rendered);
      entries[name] = entry;
    });
    attributeOrigins.set(node, entries);
  });
  document.documentElement.lang = activeLanguage;
  languageControl.value = activeLanguage;
  observer.observe(document.documentElement, {subtree: true, childList: true, characterData: true, attributes: true,
    attributeFilter: ['aria-label', 'title', 'placeholder', 'data-agg-text']});
}
const observer = new MutationObserver(paintLanguage);
function chooseLanguage(stored, recorded, browser) {
  if (I18N.catalogues[stored]) return stored;
  if (recorded) return I18N.catalogues[recorded] ? recorded : 'en';
  const primary = (browser || '').toLowerCase().split('-')[0];
  return I18N.catalogues[primary] ? primary : 'en';
}
let savedLanguage = null;
try { savedLanguage = localStorage.getItem(I18N.storageKey); } catch (error) {}
activeLanguage = chooseLanguage(savedLanguage, I18N.recorded, navigator.language);
languageControl.addEventListener('change', () => {
  activeLanguage = languageControl.value;
  try { localStorage.setItem(I18N.storageKey, activeLanguage); } catch (error) {}
  paintLanguage();
});
paintLanguage();
"""
