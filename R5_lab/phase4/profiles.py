"""Fixed configurations for the offline camera board."""
SIMPLE = ('clean','no_bridge')
FOLLOW = ('combined','cold','watch','no_config') + SIMPLE
APP = ('board','hci','transport','joint','native','serial','timing','input','ui4') + FOLLOW
HAL = ('hal','trial','stock','lazy','power','vnet','osal','rome')
PROFILES = APP + HAL + ('wcn','isolate')
COUNTERS = ('ui4',) + FOLLOW
FILTER = ('native','serial','timing','input') + COUNTERS
WITH_CP = ('transport','joint','isolate') + tuple(n for n in FILTER if n!='no_bridge')
WITH_PTY = ('hci','joint','wcn') + FILTER + HAL
