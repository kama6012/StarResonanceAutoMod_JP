"""Select TCP connections by the game executable, not its installation path."""

import socket

import psutil


# Names from BPSR-ZDPS Utils.GameCapturePreferenceToExeNames (commit db554ada).
GAME_EXECUTABLES = {
    'steam': ('BPSR_STEAM',),
    'standalone': ('BPSR',),
    'epic': ('BPSR_EPIC',),
    'haoplaysea': ('StarSEA',),
    'xdg': ('StarASIA',),
    'haoplayseasteam': ('StarSEA_STEAM',),
    'xdgsteam': ('StarASIA_STEAM',),
    'wegame': ('Star',),
}
PREFERENCES = ('legacy', 'auto', *GAME_EXECUTABLES, 'custom')


def executable_names(preference, custom_name=None):
    if preference == 'custom':
        if not custom_name or '/' in custom_name or '\\' in custom_name:
            raise ValueError('custom requires an executable name, not a path')
        names = (custom_name,)
    elif preference == 'auto':
        names = tuple(name for group in GAME_EXECUTABLES.values() for name in group)
    else:
        names = GAME_EXECUTABLES[preference]
    return frozenset((name if name.lower().endswith('.exe') else name + '.exe').casefold() for name in names)


def game_connections(preference, custom_name=None, *, strict=False):
    """Return exact local/remote TCP endpoint pairs; never broaden on errors."""
    names = executable_names(preference, custom_name)
    connections = set()
    for process in psutil.process_iter(['name']):
        try:
            if (process.info.get('name') or '').casefold() not in names:
                continue
            get_connections = getattr(process, 'net_connections', None) or process.connections
            for conn in get_connections(kind='tcp4'):
                if conn.family == socket.AF_INET and conn.laddr and conn.raddr:
                    connections.add(((conn.laddr.ip, conn.laddr.port), (conn.raddr.ip, conn.raddr.port)))
        except psutil.AccessDenied:
            if strict:
                raise
        except (psutil.NoSuchProcess, psutil.ZombieProcess):
            continue
    return frozenset(connections)