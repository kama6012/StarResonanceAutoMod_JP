"""
网络抓包模块
"""

from i18n import t, normalize_language

import io
import socket
import struct
import threading
import time
import logging
from typing import Optional, Callable, Dict, Any
from scapy.all import sniff, IP, TCP, UDP, Raw
import zstandard as zstd
import json
from collections import deque
from BlueProtobuf_pb2 import SyncContainerData, CharSerialize, ItemPackage, Package, Item, ModNewAttr
from logging_config import get_logger
from module_parser import ModuleParser
from game_capture_preference import game_connections

logger = get_logger(__name__)

PENDING_PACKET_TTL = 3.0
PENDING_MAX_PACKETS = 512
PENDING_MAX_BYTES = 2 * 1024 * 1024
CONNECTION_REFRESH_INTERVAL = 1.0
CONNECTION_RETRY_INTERVAL = 0.2


class BinaryReader:
    """二进制数据读取器"""
    
    def __init__(self, buffer: bytes, offset: int = 0):
        self.buffer = buffer
        self.offset = offset
        
    def readUInt64(self) -> int:
        """读取64位无符号整数(大端序)"""
        value = struct.unpack('>Q', self.buffer[self.offset:self.offset + 8])[0]
        self.offset += 8
        return value
        
    def readUInt32(self) -> int:
        """读取32位无符号整数(大端序)"""
        value = struct.unpack('>I', self.buffer[self.offset:self.offset + 4])[0]
        self.offset += 4
        return value
        
    def peekUInt32(self) -> int:
        """查看32位无符号整数(大端序)，不推进偏移量"""
        return struct.unpack('>I', self.buffer[self.offset:self.offset + 4])[0]
        
    def readUInt16(self) -> int:
        """读取16位无符号整数(大端序)"""
        value = struct.unpack('>H', self.buffer[self.offset:self.offset + 2])[0]
        self.offset += 2
        return value
        
    def readBytes(self, length: int) -> bytes:
        """读取指定长度的字节"""
        value = self.buffer[self.offset:self.offset + length]
        self.offset += length
        return value
        
    def remaining(self) -> int:
        """返回剩余字节数"""
        return len(self.buffer) - self.offset
        
    def readRemaining(self) -> bytes:
        """读取剩余的所有字节"""
        value = self.buffer[self.offset:]
        self.offset = len(self.buffer)
        return value


class PacketCapture:
    """网络数据包抓取器"""
    
    def __init__(self, interface: str = None, lang: str = 'en', game_capture_preference: str = None, game_capture_custom_exe: str = None):
        """
        初始化抓包器
        
        Args:
            interface: 网络接口名称, None表示自动选择
        """
        self.interface = interface
        self.lang = normalize_language(lang)
        self.game_capture_preference = game_capture_preference
        self.game_capture_custom_exe = game_capture_custom_exe
        self.game_connections = frozenset()
        self._game_connection_status = None
        self._pending_packets = deque()
        self._pending_bytes = 0
        self._connection_lock = threading.RLock()
        self._refresh_lock = threading.Lock()
        self._refresh_event = threading.Event()
        self.is_running = False
        self.callback = None
        self.packet_count = 0
        self.sync_container_count = 0
        
        self.current_server = ''
        self.tcp_cache = {}
        self.tcp_next_seq = -1
        self.tcp_last_time = 0
        self.tcp_lock = threading.Lock()
        self._data = b''

        self.module_parser = ModuleParser(lang=self.lang)
        
    def start_capture(self, callback: Callable[[Dict[str, Any]], None] = None):
        """
        开始抓包
        
        Args:
            callback: 数据包处理回调函数
        """
        self.callback = callback
        self.is_running = True
        self._refresh_event.clear()
        if self.game_capture_preference not in (None, 'legacy'):
            self._refresh_game_connections()
            threading.Thread(target=self._game_connections_loop, daemon=True).start()
        
        logger.info(t(self.lang, 'Starting capture, interface: {p0}', zh=f"开始抓包，接口: {self.interface or '自动'}", p0=self.interface or t(self.lang, 'Auto', zh='自动')))
        
        # 在新线程中运行抓包
        capture_thread = threading.Thread(target=self._capture_loop)
        capture_thread.daemon = True
        capture_thread.start()
        
        # 启动定时清理线程
        cleanup_thread = threading.Thread(target=self._cleanup_loop)
        cleanup_thread.daemon = True
        cleanup_thread.start()
        
    def stop_capture(self):
        """停止抓包"""
        self.is_running = False
        self._refresh_event.set()
        with self._connection_lock:
            self._pending_packets.clear()
            self._pending_bytes = 0
            self.game_connections = frozenset()
        logger.info(t(self.lang, 'Capture stopped', zh='停止抓包'))

    def _refresh_game_connections(self):
        with self._refresh_lock:
            try:
                connections = game_connections(self.game_capture_preference, self.game_capture_custom_exe, strict=True)
            except Exception as e:
                with self._connection_lock:
                    self.game_connections = frozenset()
                    self._expire_pending(time.monotonic())
                self._game_connection_status = None
                logger.warning(t(self.lang, 'Failed to inspect game connections: {p0}', zh=f'无法检查游戏连接: {e}', p0=e))
                return
            with self._connection_lock:
                if not self.is_running:
                    return
                self.game_connections = connections
                self._expire_pending(time.monotonic())
                retained = deque()
                while self._pending_packets:
                    created, key, server, seq, payload = self._pending_packets.popleft()
                    if key in connections or (key[1], key[0]) in connections:
                        self._pending_bytes -= len(payload)
                        self._process_tcp_stream(server, seq, payload)
                        if not self.is_running:
                            self._pending_packets.clear()
                            retained.clear()
                            self._pending_bytes = 0
                            break
                    else:
                        retained.append((created, key, server, seq, payload))
                self._pending_packets = retained
            available = bool(connections)
            if available != self._game_connection_status:
                if available:
                    logger.info(t(self.lang, 'Game TCP connections found: {p0}', zh=f'找到游戏 TCP 连接: {len(connections)}', p0=len(connections)))
                else:
                    logger.warning(t(self.lang, 'No matching game TCP connection; check the game, interface and permissions', zh='未找到匹配的游戏 TCP 连接，请检查游戏、网络接口和权限'))
                self._game_connection_status = available

    def _expire_pending(self, now):
        while self._pending_packets and now - self._pending_packets[0][0] >= PENDING_PACKET_TTL:
            self._pending_bytes -= len(self._pending_packets.popleft()[4])

    def _game_connections_loop(self):
        while self.is_running:
            self._refresh_event.wait(CONNECTION_REFRESH_INTERVAL)
            self._refresh_event.clear()
            if self.is_running:
                # Bound process-table queries even when unrelated traffic is busy.
                time.sleep(CONNECTION_RETRY_INTERVAL)
            if self.is_running:
                self._refresh_game_connections()
        
    def _capture_loop(self):
        """抓包主循环"""
        try:
            # 使用scapy进行抓包
            sniff(
                iface=self.interface,
                prn=self._process_packet,
                store=0,
                stop_filter=lambda _: not self.is_running
            )
        except Exception as e:
            logger.error(t(self.lang, 'Capture failed: {p0}', zh=f'抓包过程中发生错误: {e}', p0=e))
            
    def _process_packet(self, packet):
        """处理单个数据包"""
        if not self.is_running:
            return
            
        self.packet_count += 1
        
        try:
            # 检查是否是TCP包
            if TCP in packet and IP in packet:
                self._process_tcp_packet(packet)
        except Exception as e:
            logger.debug(t(self.lang, 'Packet processing failed: {p0}', zh=f'处理数据包时发生错误: {e}', p0=e))
            
    def _process_tcp_packet(self, packet):
        """处理TCP数据包"""
        # 获取IP和TCP信息
        ip_layer = packet[IP]
        tcp_layer = packet[TCP]
        
        src_addr = ip_layer.src
        dst_addr = ip_layer.dst
        src_port = tcp_layer.sport
        dst_port = tcp_layer.dport
        seq = tcp_layer.seq
        
        # 构建服务器标识
        src_server = f"{src_addr}:{src_port} -> {dst_addr}:{dst_port}"
        
        # 获取TCP负载
        if Raw in packet:
            payload = bytes(packet[Raw])
            if self.game_capture_preference not in (None, 'legacy'):
                src, dst = (src_addr, src_port), (dst_addr, dst_port)
                with self._connection_lock:
                    if not self.is_running:
                        return
                    self._expire_pending(time.monotonic())
                    key = (src, dst) if (src, dst) in self.game_connections else (dst, src)
                    if key not in self.game_connections:
                        if len(payload) <= PENDING_MAX_BYTES:
                            while self._pending_packets and (len(self._pending_packets) >= PENDING_MAX_PACKETS or self._pending_bytes + len(payload) > PENDING_MAX_BYTES):
                                self._pending_bytes -= len(self._pending_packets.popleft()[4])
                            # Unknown direction is resolved against both orientations on refresh.
                            self._pending_packets.append((time.monotonic(), (src, dst), src_server, seq, payload))
                            self._pending_bytes += len(payload)
                            self._refresh_event.set()
                        return
                    self._process_tcp_stream(src_server, seq, payload)
            else:
                self._process_tcp_stream(src_server, seq, payload)
            
    def _process_tcp_stream(self, src_server: str, seq: int, payload: bytes):
        """处理TCP流数据"""
        with self.tcp_lock:
            # 服务器识别逻辑
            if self.current_server != src_server:
                if self._identify_game_server(payload):
                    self.current_server = src_server
                    self._clear_tcp_cache()
                    self.tcp_next_seq = seq
                    logger.info(t(self.lang, 'Game server detected: {p0}', zh=f'识别到游戏服务器: {src_server}', p0=src_server))
                else:
                    return  # 不是游戏服务器，跳过
            
            # 如果还没有识别到服务器，跳过
            if not self.current_server:
                return
                
            # TCP流重组逻辑
            if self.tcp_next_seq == -1:
                logger.error(t(self.lang, 'TCP reassembly failed: tcp_next_seq is -1', zh='TCP流重组错误: tcp_next_seq 为 -1'))
                if len(payload) > 4 and struct.unpack('>I', payload[:4])[0] < 0x0fffff:
                    self.tcp_next_seq = seq
                return
                
            # 缓存数据包
            if ((seq - self.tcp_next_seq) & 0xffffffff) < 0x80000000:
                if len(payload) > len(self.tcp_cache.get(seq, b'')):
                    self.tcp_cache[seq] = payload
            else:
                overlap = (self.tcp_next_seq - seq) & 0xffffffff
                if overlap < len(payload):
                    self.tcp_cache[self.tcp_next_seq] = payload[overlap:]
                
            # 按顺序处理数据包
            while self.tcp_next_seq in self.tcp_cache:
                seq = self.tcp_next_seq
                cached_data = self.tcp_cache[seq]
                self._data = self._data + cached_data if self._data else cached_data
                self.tcp_next_seq = (seq + len(cached_data)) & 0xffffffff
                del self.tcp_cache[seq]
                self.tcp_last_time = time.time()
                for cached_seq in list(self.tcp_cache):
                    overlap = (self.tcp_next_seq - cached_seq) & 0xffffffff
                    if 0 < overlap < 0x80000000:
                        data = self.tcp_cache.pop(cached_seq)
                        if overlap < len(data):
                            self.tcp_cache[self.tcp_next_seq] = data[overlap:]
                
            # 处理完整的数据包
            self._process_complete_packets()
            
    def _identify_game_server(self, payload: bytes) -> bool:
        """识别游戏服务器"""
        if len(payload) < 10:
            return False
            
        try:
            if payload[4] == 0:
                data = payload[10:]
                if data:
                    # 检查游戏服务器签名
                    signature = b'\x00\x63\x33\x53\x42\x00'
                    stream = io.BytesIO(data)
                    while True:
                        # 读4字节长度
                        len_buf = stream.read(4)
                        if len(len_buf) < 4:
                            break
                        length = int.from_bytes(len_buf, byteorder="big")

                        # 读实际数据
                        data1 = stream.read(length - 4)
                        if not data1:
                            break

                        # 检查签名
                        if data1[5:5+len(signature)] == signature:
                            return True
                        
            if len(payload) == 0x62:
                # 检查登录返回包特征
                signature = b'\x00\x00\x00\x62\x00\x03\x00\x00\x00\x01'
                if payload[:10] == signature and payload[14:20] == b'\x00\x00\x00\x00\x0a\x4e':
                    return True
                    
        except Exception as e:
            logger.debug(t(self.lang, 'Server detection failed: {p0}', zh=f'服务器识别失败: {e}', p0=e))
            
        return False
        
    def _clear_tcp_cache(self):
        """清理TCP缓存"""
        self._data = b''
        self.tcp_next_seq = -1
        self.tcp_last_time = 0
        self.tcp_cache.clear()
        
    def _process_complete_packets(self):
        """处理完整的数据包"""
        while len(self._data) > 4:
            try:
                packet_size = struct.unpack('>I', self._data[:4])[0]
                
                if packet_size < 6 or packet_size > 0x0fffff:
                    logger.error(t(self.lang, 'Invalid packet length: {p0}', zh=f'无效的数据包长度: {packet_size}', p0=packet_size))
                    self._data = b''
                    break
                if len(self._data) < packet_size:
                    break
                    
                # 提取完整数据包
                packet = self._data[:packet_size]
                self._data = self._data[packet_size:]
                
                # 分析数据包负载
                self._analyze_payload(packet, "TCP")
                
            except Exception as e:
                logger.debug(t(self.lang, 'Frame processing failed: {p0}', zh=f'处理完整数据包失败: {e}', p0=e))
                break
            
    def _analyze_payload(self, payload: bytes, protocol: str):
        """分析数据包负载"""
        if len(payload) < 4:
            return
            
        try:
            # 尝试解析为SyncContainerData
            parsed_data = self._parse_sync_container_data(payload)
            if parsed_data:
                self.sync_container_count += 1
                logger.debug(t(self.lang, 'Found SyncContainerData packet #{p0}', zh=f'发现SyncContainerData数据包 #{self.sync_container_count}', p0=self.sync_container_count))
                
                if self.callback:
                    self.callback(parsed_data)
                    
        except Exception as e:
            logger.debug(t(self.lang, 'Packet parsing failed: {p0}', zh=f'解析数据包失败: {e}', p0=e))
            
    def _parse_sync_container_data(self, payload: bytes) -> Optional[Dict[str, Any]]:
        """
        解析SyncContainerData数据包
        
        Args:
            payload: 原始数据包负载
            
        Returns:
            解析后的数据, 如果不是SyncContainerData则返回None
        """
        try:
            # 使用BinaryReader进行流式读取
            packets_reader = BinaryReader(payload)
            
            # 处理多个数据包
            while packets_reader.remaining() > 0:
                packet_size = packets_reader.peekUInt32()
                if packet_size < 6:
                    logger.debug(t(self.lang, 'Invalid packet received', zh='收到无效数据包'))
                    return None
                    
                # 读取完整数据包
                packet_data = packets_reader.readBytes(packet_size)
                packet_reader = BinaryReader(packet_data)
                
                # 读取包长度和包类型
                packet_size = packet_reader.readUInt32()
                packet_type = packet_reader.readUInt16()
                
                # 解析包类型
                is_zstd_compressed = (packet_type & 0x8000) != 0
                msg_type_id = packet_type & 0x7fff
                
                # 根据消息类型处理
                if msg_type_id == 2:  # Notify
                    result = self._process_notify_msg(packet_reader, is_zstd_compressed)
                    if result:
                        return result
                elif msg_type_id == 6:  # FrameDown
                    result = self._process_frame_down_msg(packet_reader, is_zstd_compressed)
                    if result:
                        return result
                        
        except Exception as e:
            logger.debug(t(self.lang, 'SyncContainerData parsing failed: {p0}', zh=f'解析SyncContainerData失败: {e}', p0=e))
            
        return None
        
    def _process_notify_msg(self, reader: BinaryReader, is_zstd_compressed: bool) -> Optional[Dict[str, Any]]:
        """处理Notify消息, 使用流式读取"""
        try:
            # 读取serviceUuid, stubId, methodId
            service_uuid = reader.readUInt64()
            stub_id = reader.readUInt32()
            method_id = reader.readUInt32()
            
            # 检查serviceUuid是否为游戏服务器标识
            GAME_SERVICE_UUID = 0x0000000063335342
            if service_uuid != GAME_SERVICE_UUID:
                logger.debug(t(self.lang, 'Skipping NotifyMsg with serviceId {p0}', zh=f'跳过serviceId为 {service_uuid} 的NotifyMsg', p0=service_uuid))
                return None
                
            logger.debug(t(self.lang, 'methodId={p0} isZstdCompressed={p1}', zh=None, p0=method_id, p1=is_zstd_compressed))
            
            # 读取剩余数据
            msg_payload = reader.readRemaining()
            
            # 解压缩
            if is_zstd_compressed:
                try:
                    dctx = zstd.ZstdDecompressor()
                    msg_payload = dctx.decompress(msg_payload, max_output_size=1024*1024)
                    logger.debug(t(self.lang, 'Notify decompressed, size: {p0}', zh=f'Notify解压缩成功, 解压缩后数据长度: {len(msg_payload)}', p0=len(msg_payload)))
                except Exception as e:
                    logger.debug(t(self.lang, 'Notify zstd decompression failed: {p0}', zh=f'Notify zstd解压缩失败: {e}', p0=e))
                    
            # 根据methodId处理
            SYNC_CONTAINER_DATA_METHOD = 0x00000015
            SyncNearEntities = 0x00000006
            SyncContainerDirtyData = 0x00000016
            SyncNearDeltaInfo = 0x0000002d
            SyncToMeDeltaInfo = 0x0000002e
            
            if method_id == SYNC_CONTAINER_DATA_METHOD:
                logger.debug(t(self.lang, 'SyncContainerData packet', zh='SyncContainerData数据包'))
                logger.debug(t(self.lang, 'Found SyncContainerData packet (serviceUuid: 0x{p0:016x}, methodId: 0x{p1:08x})', zh=f'发现SyncContainerData数据包 (serviceUuid: 0x{service_uuid:016x}, methodId: 0x{method_id:08x})', p0=service_uuid, p1=method_id))
                
                # 解析protobuf数据
                sync_data = SyncContainerData()
                sync_data.ParseFromString(msg_payload)
                
                # 通过回调函数传递数据，而不是直接处理
                if self.callback:
                    self.callback({'v_data': sync_data.VData})


            elif method_id == SyncNearEntities:
                logger.debug(t(self.lang, 'Found SyncNearEntities packet', zh='发现SyncNearEntities数据包'))
            elif method_id == SyncContainerDirtyData:
                logger.debug(t(self.lang, 'Found SyncContainerDirtyData packet', zh='发现SyncContainerDirtyData数据包'))
            elif method_id == SyncNearDeltaInfo:
                logger.debug(t(self.lang, 'Found SyncNearDeltaInfo packet', zh='发现SyncNearDeltaInfo数据包'))
            elif method_id == SyncToMeDeltaInfo:
                logger.debug(t(self.lang, 'Found SyncToMeDeltaInfo packet', zh='发现SyncToMeDeltaInfo数据包'))
            else:
                logger.debug(t(self.lang, 'Skipping NotifyMsg with methodId {p0}', zh=f'跳过methodId为 {method_id} 的NotifyMsg', p0=method_id))
                
        except Exception as e:
            logger.debug(t(self.lang, 'Notify processing failed: {p0}', zh=f'处理Notify消息失败: {e}', p0=e))
            
        return None
        
    def _process_frame_down_msg(self, reader: BinaryReader, is_zstd_compressed: bool) -> Optional[Dict[str, Any]]:
        """处理FrameDown消息, 使用流式读取"""
        try:
            # 读取服务器序列号
            server_sequence_id = reader.readUInt32()
            
            if reader.remaining() == 0:
                return None
                
            # 读取嵌套数据包
            nested_packet = reader.readRemaining()
            
            # 解压缩
            if is_zstd_compressed:
                try:
                    dctx = zstd.ZstdDecompressor()
                    nested_packet = dctx.decompress(nested_packet, max_output_size=1024*1024)
                    logger.debug(t(self.lang, 'FrameDown decompressed, size: {p0}', zh=f'FrameDown解压缩成功, 解压缩后数据长度: {len(nested_packet)}', p0=len(nested_packet)))
                except Exception as e:
                    logger.debug(t(self.lang, 'FrameDown zstd decompression failed: {p0}', zh=f'FrameDown zstd解压缩失败: {e}', p0=e))
                    # 继续处理原始数据
                    
            logger.debug(t(self.lang, 'Processing nested FrameDown, server sequence: {p0}', zh=f'处理FrameDown嵌套数据包, 服务器序列号: {server_sequence_id}', p0=server_sequence_id))
            
            # 递归处理嵌套数据包
            return self._parse_sync_container_data(nested_packet)
            
        except Exception as e:
            logger.debug(t(self.lang, 'FrameDown processing failed: {p0}', zh=f'处理FrameDown消息失败: {e}', p0=e))
            
        return None

    def _cleanup_loop(self):
        """定时清理循环"""
        while self.is_running:
            try:
                time.sleep(10)  # 每10秒清理一次
                self._cleanup_expired_cache()
            except Exception as e:
                logger.debug(t(self.lang, 'Cache cleanup failed: {p0}', zh=f'清理缓存时发生错误: {e}', p0=e))
                
    def _cleanup_expired_cache(self):
        """清理过期的缓存"""
        FRAGMENT_TIMEOUT = 30  # 30秒超时
        
        with self.tcp_lock:
            current_time = time.time()
            
            # 清理过期的TCP缓存
            expired_seqs = []
            for seq in self.tcp_cache:
                if current_time - self.tcp_last_time > FRAGMENT_TIMEOUT:
                    expired_seqs.append(seq)
                    
            for seq in expired_seqs:
                del self.tcp_cache[seq]
                
            if expired_seqs:
                logger.debug(t(self.lang, 'Removed {p0} expired TCP cache entries', zh=f'清理了 {len(expired_seqs)} 个过期的TCP缓存项', p0=len(expired_seqs)))
                
            # 检查连接超时
            if self.tcp_last_time and current_time - self.tcp_last_time > FRAGMENT_TIMEOUT:
                logger.warning(t(self.lang, 'No next packet; game closed or disconnected? seq: {p0}', zh='无法捕获下一个数据包! 游戏是否已关闭或断开连接?seq: ' + str(self.tcp_next_seq), p0=self.tcp_next_seq))
                self.current_server = ''
                self._clear_tcp_cache()
