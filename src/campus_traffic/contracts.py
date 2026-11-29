"""仅依赖标准库的服务窗口与诊断记录契约。"""
WEEKS = tuple(range(1, 19))
DAYS_OF_WEEK = tuple(range(1, 6))
SERVICE_WINDOWS = (('07:30', '08:00'), ('09:40', '10:10'), ('11:50', '12:20'), ('14:00', '14:30'), ('16:10', '16:40'), ('18:20', '18:50'), ('19:00', '19:30'), ('21:10', '21:40'))
DEMAND_EVENT_TIMES = tuple(start for start, _ in SERVICE_WINDOWS)
GRID_KEY_COLUMNS = ('week', 'day_of_week', 'demand_event_time', 'station_id')
VALIDATION_COLUMNS = ('stage', 'record_type', 'source_id', 'error_type', 'error_message', 'action')
VALIDATION_IDENTITY_COLUMNS = ('stage', 'record_type', 'source_id', 'error_type')

def make_issue(record_type, error_type, error_message, *, stage, source_id='', action='stop_generation'):
    return dict(stage=stage, record_type=record_type, source_id=source_id, error_type=error_type, error_message=error_message, action=action)

LEGACY_SERVICE_WINDOWS = (("07:30", "08:00"), ("09:40", "10:10"), ("11:50", "12:20"), ("12:20", "12:50"), ("12:50", "13:20"), ("14:00", "14:30"), ("16:10", "16:40"), ("18:20", "18:50"), ("19:00", "19:30"), ("19:30", "20:00"), ("21:10", "21:40"))
