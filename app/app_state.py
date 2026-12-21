"""
Saving settings to config.ini and remembering the last status between runs.
"""
import json
import os
import re

from .session_log import default_data_dir

CONFIG_PATH = "config.ini"
CONFIG_TEMPLATE = "config.ini.example"


def update_ini_text(text, values):
    """Set {(section, key): value} in INI text, keeping comments and layout.

    Keys and sections match case-insensitively, as configparser reads them.
    Missing keys are added at the end of their section; missing sections are
    appended.
    """
    lines = text.splitlines()
    pending = {(s.lower(), k.lower()): (s, k, str(v)) for (s, k), v in values.items()}
    section = None
    section_end = {}  # section -> index after its last non-blank line
    section_names = {}
    out = []
    for line in lines:
        header = re.match(r"\s*\[([^\]]+)\]\s*$", line)
        if header:
            section = header.group(1).strip().lower()
            section_names[section] = header.group(1).strip()
            out.append(line)
            section_end[section] = len(out)
            continue
        entry = re.match(r"\s*([^#;=\s][^=]*?)\s*=", line)
        if section is not None and entry and (section, entry.group(1).lower()) in pending:
            _, key, value = pending.pop((section, entry.group(1).lower()))
            line = f"{entry.group(1)} = {value}"
        out.append(line)
        if section is not None and line.strip():
            section_end[section] = len(out)

    # Insert keys whose section exists, last section first so indexes stay valid
    by_section = {}
    for (sec, _), (sec_name, key, value) in pending.items():
        by_section.setdefault(sec, (sec_name, []))[1].append(f"{key} = {value}")
    for sec in sorted((s for s in by_section if s in section_end),
                      key=lambda s: section_end[s], reverse=True):
        out[section_end[sec]:section_end[sec]] = by_section.pop(sec)[1]
    for sec_name, new_lines in by_section.values():
        if out and out[-1].strip():
            out.append("")
        out.append(f"[{sec_name}]")
        out.extend(new_lines)
    return "\n".join(out) + "\n"


def save_config(values, path=CONFIG_PATH, template=CONFIG_TEMPLATE):
    """Write settings into config.ini, starting from the example file if it doesn't exist yet."""
    source = path if os.path.exists(path) else template
    try:
        with open(source, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        text = ""
    new_text = update_ini_text(text, values)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(new_text)
    os.replace(tmp, path)


def last_status_path():
    return os.path.join(default_data_dir(), "last_status.json")


def load_last_status(path=None):
    """The status saved by save_last_status, or None if there isn't a readable one."""
    try:
        with open(path or last_status_path(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def save_last_status(data, path=None):
    _save_json(data, path or last_status_path())


def _save_json(data, path):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


RECENT_LIMIT = 5


def recent_statuses_path():
    return os.path.join(default_data_dir(), "recent_statuses.json")


def recent_key(form):
    """What makes two statuses the same recent game: its title and console."""
    return (str(form.get('game') or '').strip(), str(form.get('console') or '').strip())


def add_recent(recent, form, limit=RECENT_LIMIT):
    """The recent list with this form (as the app's form_state()) first, without an older copy."""
    key = recent_key(form)
    if not key[0]:
        return list(recent)
    return ([form] + [f for f in recent if recent_key(f) != key])[:limit]


def load_recent_statuses(path=None):
    """Saved recent forms, newest first; [] if there isn't a readable file."""
    try:
        with open(path or recent_statuses_path(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    return [f for f in data if isinstance(f, dict) and recent_key(f)[0]][:RECENT_LIMIT]


def save_recent_statuses(recent, path=None):
    _save_json(list(recent), path or recent_statuses_path())


FAVOURITES_LIMIT = 50


def favourites_path():
    return os.path.join(default_data_dir(), "favourites.json")


def load_favourites(path=None):
    """Saved favourites, [{'name', 'form'}] in the order you saved them; [] if unreadable."""
    try:
        with open(path or favourites_path(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    favourites, names = [], set()
    for item in data:
        if (isinstance(item, dict) and isinstance(item.get('form'), dict)
                and str(item.get('name') or '').strip() and item['name'].strip() not in names):
            names.add(item['name'].strip())
            favourites.append({'name': item['name'].strip(), 'form': item['form']})
    return favourites[:FAVOURITES_LIMIT]


def save_favourites(favourites, path=None):
    _save_json(list(favourites), path or favourites_path())


def put_favourite(favourites, name, form):
    """The list with this favourite saved: replacing one of the same name in its place, else added last."""
    name = str(name).strip()
    item = {'name': name, 'form': form}
    if any(f['name'] == name for f in favourites):
        return [item if f['name'] == name else f for f in favourites]
    return list(favourites) + [item]
