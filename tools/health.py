#!/usr/bin/env python3
"""Redacted, read-only health checks shared by the editor, team hooks and CLI."""
import argparse
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'launcher'))
from policy import Denied, Policy, checked_skill, load_json, server_definition
sys.path.insert(0, str(Path(__file__).resolve().parent))
from native_roles import read_native, native_issue
from paseo_skills import bundled_skills, controlled, refresh


def role_issue(home, provider, *, config=None, policy=None):
    """Return an actionable issue; inspecting a role never changes its grants."""
    home = Path(home)
    path = home / 'role-allowlist/policy.json'
    try:
        config = config if config is not None else load_json((home / 'config.json').read_bytes())
        policy = policy if policy is not None else load_json(path.read_bytes())
        role = policy['roles'][provider]
        profiles = [p for p in config['daemon']['agentProfiles']
                    if p['provider'] == provider or p['id'] == role['profile']]
        if len(profiles) != 1 or profiles[0]['provider'] != provider or profiles[0]['id'] != role['profile']:
            return '角色与 provider 的绑定不唯一或缺失'
        alias = config['agents']['providers'].get(provider, {})
        command = alias.get('command', [])
        if alias.get('extends') != 'codex' or len(command) != 4 or command[1:] != [
                str(home / 'role-allowlist/bundle/launcher/main.py'), str(path), provider]:
            return '角色启动入口与受管策略不匹配'
        if not Path(command[0]).is_absolute() or not os.access(command[0], os.X_OK):
            return '角色启动解释器不存在或不可执行'
        if not Path(command[1]).is_file():
            return '角色启动器文件缺失'
        model = profiles[0].get('model', '')
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._:-]{0,199}', model):
            return '角色模型 ID 缺失或格式无效'
        for ref in role['skills']:
            try:
                checked_skill(ref)
            except (Denied, OSError, ValueError, TypeError, KeyError):
                return f"技能 {Path(ref.get('path', 'unknown')).parent.name} 来源失效，请核对文件及授权"
        for name, ref in role['mcp'].items():
            try:
                server_definition(name, ref)
            except (Denied, OSError, ValueError, TypeError, KeyError):
                return f'MCP {name} 来源已变更、缺失或不可用，请核对来源授权'
        Policy(path, provider).verify(refresh_official=False)
        return None
    except Denied as error:
        return '角色配置校验失败：' + str(error)[:300]
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return '角色配置缺失或格式无效，请检查该主机的 Robots 安装'


def audit(home, *, roles_only=False, team=False):
    home = Path(home)
    directory = home / 'role-allowlist'
    config = load_json((home / 'config.json').read_bytes())
    policy = load_json((directory / 'policy.json').read_bytes())
    roles = []
    for provider, role in policy['roles'].items():
        profile = next((p for p in config['daemon']['agentProfiles'] if p['id'] == role['profile']), {})
        issue = role_issue(home, provider, config=config, policy=policy)
        roles.append({'provider': provider, 'profile': role['profile'], 'name': profile.get('name', provider),
                      **({'archived': True} if role.get('archived') is True else {}),
                      'ok': issue is None, 'issue': issue})
    _, native = read_native(directory / "native-roles.json", config)
    for ident, role in native.items():
        issue = native_issue(role["engine"], config)
        roles.append(dict(provider=role["engine"], profile=ident, name=role["name"], ok=issue is None, issue=issue))
    result = {'roles': roles, 'sources': [], 'installationIssues': []}
    if team:
        # Only the internal team hook needs prompts. Public reports stay redacted.
        result["native"] = native
    if not roles_only:
        for entry in load_json((directory / 'sources.json').read_bytes()):
            ref = entry['ref']; issue = None
            try:
                if entry['kind'] == 'skill':
                    checked_skill(ref)
                else:
                    server_definition(entry['name'], ref)
            except (Denied, OSError, ValueError, TypeError, KeyError) as error:
                issue = str(error) if isinstance(error, Denied) else '来源文件不可读取或格式无效'
            result['sources'].append({'kind': entry['kind'], 'name': entry.get('name') or Path(ref['path']).parent.name,
                                      'ok': issue is None, 'issue': issue})
        for path in [home / 'config.json', directory, directory / 'policy.json', directory / 'sources.json']:
            try:
                controlled(path)
            except (Denied, OSError):
                result['installationIssues'].append('配置文件权限或真实路径异常：' + str(path))
        if not config.get('pluginsEnabled') or not config.get('plugins', {}).get('codex-role-allowlist', {}).get('enabled'):
            result['installationIssues'].append('Robots 插件未启用')
        trust = directory / 'paseo-skills.json'
        try:
            controlled(trust)
            settings = load_json(trust.read_bytes())
            bundled_skills(Path(settings['app']))
            controlled(Path(settings['skillsRoot']))
        except (Denied, OSError, ValueError, TypeError, KeyError):
            result['installationIssues'].append('Paseo 内置技能自动刷新未配置或受信安装包不可读取')
    result['ok'] = all(r['ok'] for r in roles) and all(s['ok'] for s in result['sources']) and not result['installationIssues']
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('home', type=Path, nargs='?', default=Path.home() / '.paseo')
    parser.add_argument('--roles-only', action='store_true')
    parser.add_argument('--refresh-paseo-skills', action='store_true',
                        help='Refresh only explicitly trusted bundled Paseo skills before task preflight')
    parser.add_argument('--team', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        home = args.home.resolve(strict=True)
        if args.refresh_paseo_skills:
            refresh(home / 'role-allowlist')
        report = audit(home, roles_only=args.roles_only, team=args.team)
        print(json.dumps(report, ensure_ascii=False))
        return 0 if report['ok'] else 1
    except (Denied, OSError, ValueError, KeyError, TypeError):
        print(json.dumps({'ok': False, 'roles': [], 'sources': [], 'installationIssues': ['无法读取主机角色配置']}, ensure_ascii=False))
        return 1


if __name__ == '__main__':
    sys.exit(main())
