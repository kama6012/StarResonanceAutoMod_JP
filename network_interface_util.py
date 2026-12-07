"""
网络接口工具
用于获取和选择网络接口
"""

from i18n import t, normalize_language

import subprocess
import socket
import psutil
import logging
import ipaddress
from typing import List, Dict, Optional, Tuple
from logging_config import get_logger

logger = get_logger(__name__)


def find_game_network_interfaces(interfaces: List[Dict], connections) -> List[int]:
    """Match concrete local IPv4 endpoints to active interfaces without guessing."""
    local_addresses = set()
    for local, _remote in connections:
        try:
            address = ipaddress.ip_address(local[0])
            if address.version == 4 and not address.is_unspecified and not address.is_loopback:
                local_addresses.add(str(address))
        except ValueError:
            continue
    matches = [i for i, interface in enumerate(interfaces)
            if interface.get('is_up', False) and any(
                address.get('addr') in local_addresses for address in interface.get('addresses', []))]
    matched_addresses = {address.get('addr') for i in matches for address in interfaces[i].get('addresses', [])}
    return matches if local_addresses <= matched_addresses else []


def get_network_interfaces(lang: str = 'en') -> List[Dict]:
    """
    获取所有网络接口信息
    
    Returns:
        网络接口列表, 每个接口包含name、description、addresses等信息
    """
    interfaces = []
    
    try:
        # 使用psutil获取网络接口信息
        net_if_addrs = psutil.net_if_addrs()
        net_if_stats = psutil.net_if_stats()
        
        for interface_name, addresses in net_if_addrs.items():
            # 获取接口状态
            stats = net_if_stats.get(interface_name)
            
            # 过滤掉回环接口和虚拟接口
            if interface_name.startswith(('vEthernet', 'VMware')):
                continue
                
            # 获取IPv4地址
            ipv4_addresses = []
            for addr in addresses:
                if addr.family == socket.AF_INET:
                    ipv4_addresses.append({
                        'addr': addr.address,
                        'netmask': addr.netmask,
                        'broadcast': getattr(addr, 'broadcast', None)
                    })
            
            # 只包含有IPv4地址的接口
            if ipv4_addresses:
                interface_info = {
                    'name': interface_name,
                    'description': interface_name,
                    'addresses': ipv4_addresses,
                    'is_up': stats.isup if stats else False,
                    'speed': stats.speed if stats else 0
                }
                interfaces.append(interface_info)
                
    except Exception as e:
        logger.error(t(lang, 'Failed to get network interfaces: {p0}', zh=f'获取网络接口失败: {e}', p0=e))
        
    return interfaces


def find_default_network_interface(interfaces: List[Dict], lang: str = 'en') -> Optional[int]:
    """
    查找默认网络接口
    
    Args:
        interfaces: 网络接口列表
        
    Returns:
        默认接口的索引, 如果未找到则返回None
    """
    try:
        if hasattr(subprocess, 'run'):
            result = subprocess.run(
                ['route', 'print', '0.0.0.0'], 
                capture_output=True, 
                text=True, 
                timeout=10
            )
            
            if result.returncode == 0:
                lines = result.stdout.split('\n')
                for line in lines:
                    line = line.strip()
                    if line.startswith('0.0.0.0'):
                        parts = line.split()
                        if len(parts) >= 4:
                            default_gateway = parts[3]
                            
                            # 查找包含默认网关的接口
                            for i, interface in enumerate(interfaces):
                                for addr_info in interface['addresses']:
                                    if addr_info['addr'] == default_gateway:
                                        return i
                                        
    except Exception as e:
        logger.debug(t(lang, 'Default interface detection failed: {p0}', zh=f'查找默认网络接口失败: {e}', p0=e))
        
    # 如果无法找到默认接口，尝试使用第一个活动的接口
    for i, interface in enumerate(interfaces):
        if interface.get('is_up', False):
            return i
            
    return None


def display_network_interfaces(interfaces: List[Dict], lang: str = 'en') -> None:
    """
    显示网络接口列表
    
    Args:
        interfaces: 网络接口列表
    """
    print(t(lang, 'Available Network Interfaces:', zh='可用的网络接口:'))
    for i, interface in enumerate(interfaces):
        name = interface['name']
        description = interface.get('description', name)
        is_up = "✓" if interface.get('is_up', False) else "✗"
        addresses = [addr['addr'] for addr in interface['addresses']]
        addr_str = ", ".join(addresses) if addresses else t(lang, 'No IP addresses', zh='无IP地址')
        
        print(t(lang, '  {p0:2d}. {p1} {p2}', zh=None, p0=i, p1=is_up, p2=description))
        print(t(lang, '      Addresses: {p0}', zh=f'      地址: {addr_str}', p0=addr_str))
        print(t(lang, '      Name: {p0}', zh=f'      名称: {name}', p0=name))
        print()


def select_network_interface(interfaces: List[Dict], auto_detect: bool = False, lang: str = 'en', allow_auto_empty: bool = True) -> Optional[int]:
    """
    选择网络接口
    
    Args:
        interfaces: 网络接口列表
        auto_detect: 是否自动检测默认接口
        
    Returns:
        选择的接口索引
    """
    if not interfaces:
        print(t(lang, 'No available network interfaces found!', zh='未找到可用的网络接口!'))
        return None
        
    if auto_detect:
        print(t(lang, 'Auto-detecting default network interface...', zh='自动检测默认网络接口...'))
        default_index = find_default_network_interface(interfaces, lang=lang)
        if default_index is not None:
            interface = interfaces[default_index]
            print(t(lang, 'Using network interface: {p0} - {p1}', zh=f"使用网络接口: {default_index} - {interface['description']}", p0=default_index, p1=interface['description']))
            return default_index
        else:
            print(t(lang, 'Default network interface not found!', zh='未找到默认网络接口!'))
            
    # 显示接口列表
    display_network_interfaces(interfaces, lang=lang)
    
    # 交互式选择
    while True:
        try:
            choice = input(t(lang, 'Enter network interface number: ', zh='请输入要使用的网络接口编号: ')).strip()
            if not choice:
                if not allow_auto_empty:
                    print(t(lang, 'Please enter a valid number!', zh='请输入有效的数字!'))
                    continue
                # 如果用户直接回车，尝试自动检测
                print(t(lang, 'Auto-detecting default network interface...', zh='自动检测默认网络接口...'))
                default_index = find_default_network_interface(interfaces, lang=lang)
                if default_index is not None:
                    interface = interfaces[default_index]
                    print(t(lang, 'Using network interface: {p0} - {p1}', zh=f"使用网络接口: {default_index} - {interface['description']}", p0=default_index, p1=interface['description']))
                    return default_index
                else:
                    print(t(lang, 'Default network interface not found!', zh='未找到默认网络接口!'))
                    continue
                    
            index = int(choice)
            if 0 <= index < len(interfaces):
                return index
            else:
                print(t(lang, 'Invalid interface number: {p0}', zh=f'无效的接口编号: {index}', p0=index))
        except ValueError:
            print(t(lang, 'Please enter a valid number!', zh='请输入有效的数字!'))
        except (KeyboardInterrupt, EOFError):
            print(t(lang, '\nSelection cancelled', zh='\n用户取消选择'))
            return None
