"""Windows Credential Manager storage for local AI provider secrets."""

import ctypes
import os
from ctypes import wintypes


TARGET_PREFIX = '地产成本台账管理系统/AI复核'
LEGACY_TARGET_PREFIX = '综合台账管理系统/AI复核'
CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2


class CredentialStoreError(RuntimeError):
    """Raised when Windows Credential Manager cannot complete an operation."""


class CREDENTIALW(ctypes.Structure):
    _fields_ = [
        ('Flags', wintypes.DWORD), ('Type', wintypes.DWORD),
        ('TargetName', wintypes.LPWSTR), ('Comment', wintypes.LPWSTR),
        ('LastWritten', wintypes.FILETIME), ('CredentialBlobSize', wintypes.DWORD),
        ('CredentialBlob', ctypes.POINTER(ctypes.c_ubyte)), ('Persist', wintypes.DWORD),
        ('AttributeCount', wintypes.DWORD), ('Attributes', ctypes.c_void_p),
        ('TargetAlias', wintypes.LPWSTR), ('UserName', wintypes.LPWSTR),
    ]


PCREDENTIALW = ctypes.POINTER(CREDENTIALW)


def _target(provider, prefix=TARGET_PREFIX):
    provider = str(provider or '').strip()
    if not provider:
        raise ValueError('AI 服务商不能为空')
    return f'{prefix}/{provider}'


def _advapi32():
    if os.name != 'nt':
        raise CredentialStoreError('当前系统不支持 Windows 凭据库')
    library = ctypes.WinDLL('Advapi32.dll', use_last_error=True)
    library.CredWriteW.argtypes = [PCREDENTIALW, wintypes.DWORD]
    library.CredWriteW.restype = wintypes.BOOL
    library.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(PCREDENTIALW)]
    library.CredReadW.restype = wintypes.BOOL
    library.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
    library.CredDeleteW.restype = wintypes.BOOL
    library.CredFree.argtypes = [ctypes.c_void_p]
    return library


def write_api_key(provider, api_key):
    value = str(api_key or '').strip()
    if not value:
        raise ValueError('API Key 不能为空')
    raw = value.encode('utf-16-le')
    blob = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
    credential = CREDENTIALW(
        Type=CRED_TYPE_GENERIC, TargetName=_target(provider),
        Comment='地产成本综合台账管理系统V1.3.0 AI 复核凭据', CredentialBlobSize=len(raw),
        CredentialBlob=ctypes.cast(blob, ctypes.POINTER(ctypes.c_ubyte)),
        Persist=CRED_PERSIST_LOCAL_MACHINE, UserName=str(provider),
    )
    library = _advapi32()
    if not library.CredWriteW(ctypes.byref(credential), 0):
        raise CredentialStoreError(f'无法写入 Windows 凭据库（错误 {ctypes.get_last_error()}）')


def read_api_key(provider):
    library = _advapi32()
    pointer = PCREDENTIALW()
    if not library.CredReadW(_target(provider), CRED_TYPE_GENERIC, 0, ctypes.byref(pointer)):
        error = ctypes.get_last_error()
        if error == 1168:
            return ''
        raise CredentialStoreError(f'无法读取 Windows 凭据库（错误 {error}）')
    try:
        credential = pointer.contents
        if not credential.CredentialBlob or not credential.CredentialBlobSize:
            return ''
        raw = ctypes.string_at(credential.CredentialBlob, credential.CredentialBlobSize)
        return raw.decode('utf-16-le')
    finally:
        library.CredFree(pointer)


def delete_api_key(provider):
    library = _advapi32()
    if library.CredDeleteW(_target(provider), CRED_TYPE_GENERIC, 0):
        return True
    error = ctypes.get_last_error()
    if error == 1168:
        return False
    raise CredentialStoreError(f'无法删除 Windows 凭据（错误 {error}）')


def migrate_legacy_api_key(provider):
    """Move a legacy brand credential only after the new credential is readable."""
    if read_api_key(provider):
        return False
    library = _advapi32()
    pointer = PCREDENTIALW()
    legacy_target = _target(provider, LEGACY_TARGET_PREFIX)
    if not library.CredReadW(legacy_target, CRED_TYPE_GENERIC, 0, ctypes.byref(pointer)):
        error = ctypes.get_last_error()
        if error == 1168:
            return False
        raise CredentialStoreError(f'无法读取旧 Windows 凭据（错误 {error}）')
    try:
        credential = pointer.contents
        raw = ctypes.string_at(credential.CredentialBlob, credential.CredentialBlobSize)
        legacy_key = raw.decode('utf-16-le') if raw else ''
    finally:
        library.CredFree(pointer)
    if not legacy_key:
        return False
    write_api_key(provider, legacy_key)
    # Do not delete the old value unless the new target is confirmed readable.
    if read_api_key(provider) != legacy_key:
        raise CredentialStoreError('新品牌凭据写入后无法校验')
    if not library.CredDeleteW(legacy_target, CRED_TYPE_GENERIC, 0):
        error = ctypes.get_last_error()
        if error != 1168:
            raise CredentialStoreError(f'新凭据已写入，但旧凭据未能清理（错误 {error}）')
    return True
