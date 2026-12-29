import sys
if __name__ == '__main__' and sys.argv[1:] in (['auth'], ['serve'], ['auth-profile'], ['serve-profile']):
    import bridge
    sys.exit()

from chat import chat
from toolcheck import test_tools
import threading, queue
import ctypes, json, os, secrets, socket, subprocess, tempfile, time, tomllib
import urllib.request, urllib.error
from pathlib import Path
import win32crypt
import tkinter as tk
from tkinter import ttk, messagebox

home = Path(os.environ.get('CODEX_HOME') or Path.home()/'.codex').resolve()
cfg = home/'config.toml'
profile = home/'aban.config.toml'
folder = home/'aban-local-v1'
exe = folder/'AbanCodex.exe'
vault = folder/'credentials.bin'
marker = '# AbanCodex setup v1'
def read(path):
    return path.read_bytes() if path.exists() else b''

def write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        f.write(data)
    try:
        os.replace(f.name,path)
    finally:
        Path(f.name).unlink(missing_ok=True)

def setup(key,model,remove=False):
    if not cfg.is_file():
        raise ValueError('Run Codex first. Missing '+str(cfg))
    before = cfg.read_bytes()
    text = before.decode('utf-8-sig')
    parsed = tomllib.loads(text)
    old = read(profile)
    owned = old.startswith(marker.encode()) and vault.is_file()
    if not owned and (profile.exists() or folder.exists() or 'aban' in parsed.get('model_providers',{})):
        raise ValueError('Existing Aban configuration found. No changes made.')
    if owned:
        port = json.loads(win32crypt.CryptUnprotectData(vault.read_bytes(),None,None,None,1)[1])[2]
    else:
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0))
            port = sock.getsockname()[1]
    block = f'''
{marker}
[model_providers.aban]
name = "Aban AI"
base_url = "http://127.0.0.1:{port}/v1"
wire_api = "responses"
requires_openai_auth = false

[model_providers.aban.auth]
command = {json.dumps(str(exe),ensure_ascii=False)}
args = ["auth"]
refresh_interval_ms = 60000
timeout_ms = 30000
# End AbanCodex
'''
    if owned and block not in text.replace('\r\n','\n'):
        raise ValueError('Managed settings have changed. Review config.toml first.')
    if remove:
        if not owned:
            raise ValueError('No installation from this setup found.')
        if parsed.get('model_provider')=='aban':
            raise ValueError('Switch back to OpenAI before removing Aban.')
        new = before.replace(block.encode(),b'').replace(block.replace('\n','\r\n').encode(),b'')
        if new==before:
            raise ValueError('Cannot safely remove edited configuration.')
        tomllib.loads(new.decode('utf-8-sig'))
    else:
        if not key.startswith('sk-aban-') or not key.isascii() or any(c.isspace() for c in key):
            raise ValueError('Enter your own Aban API key.')
        if not model or not model.isascii() or not all(c.isalnum() or c in '-._/:' for c in model):
            raise ValueError('Invalid model ID.')
        new = before if owned else before+block.encode()
        target = (marker+'\nmodel = '+json.dumps(model)+'\nmodel_provider = "aban"\n' + block.replace('args = ["auth"]','args = ["auth-profile"]')).encode()
        tomllib.loads(new.decode('utf-8-sig'))
        tomllib.loads(target.decode())
    backup=home/('config.toml.aban-'+str(time.time_ns())+'.bak')
    previous=read(vault)
    if not remove:
        if not owned:
            folder.mkdir()
        previous_exe = read(exe) if owned else None
        replaced = False
        try:
            # Check the subscription without starting a listener during installation.
            result = chat(dict(model=model, input='Reply only ABAN_OK'), key)
            if 'ABAN_OK' not in (result['choices'][0]['message'].get('content') or ''):
                raise ValueError('Model did not return ABAN_OK.')
            token=secrets.token_hex(32)
            data=json.dumps([key,token,port]).encode()
            write(vault,win32crypt.CryptProtectData(data,None,None,None,None,1))
            if owned:
                time.sleep(3)
            if previous_exe: write(backup.with_suffix('.exe.bak'),previous_exe)
            write(exe,Path(sys.executable).read_bytes())
            replaced = True
            if read(cfg)!=before or read(profile)!=old:
                raise ValueError('Settings changed during setup. Retry.')
            write(backup,before)
            write(profile,target)
            write(cfg,new)
        except Exception:
            if read(profile)==target:
                if old: write(profile,old)
                else: profile.unlink()
            if owned:
                if replaced:
                    if previous_exe: write(exe,previous_exe)
                    else: exe.unlink(missing_ok=True)
                write(vault,previous)
            else:
                vault.unlink(missing_ok=True)
                clean()
            raise
        return 'Connected  •  ABAN_OK\nRestart Codex. Select Aban AI in Model Providers.\nCLI: codex -p aban'
    write(backup,before)
    write(cfg,new)
    profile.unlink()
    vault.unlink()
    clean()
    return 'Aban removed. Restart Codex.'

def clean():
    for _ in range(24):
        try:
            exe.unlink(missing_ok=True)
            for name in ('bridge.log','bridge.log.1'):
                (folder/name).unlink(missing_ok=True)
            folder.rmdir()
            return
        except OSError:
            time.sleep(.25)
    raise ValueError('Close Codex and remove remaining files in '+str(folder))

def main():
    ctypes.windll.kernel32.FreeConsole()
    ctypes.windll.user32.SetProcessDPIAware()
    w=tk.Tk()
    w.title('Aban for Codex  •  v1.3.0')
    w.resizable(False,False)
    f=ttk.Frame(w,padding=26)
    f.pack()
    def label(t,font=('Segoe UI',10)):
        ttk.Label(f,text=t,font=font,wraplength=460).pack(anchor='w',pady=4)
    label('Aban for Codex',('Segoe UI Semibold',19))
    label('Keep your current provider. Add Aban for new chats.')
    label('Aban API key (leave empty to reuse your saved key)' if vault.is_file() else 'Aban API key')
    field=ttk.Entry(f,width=52,show='*',font=('Segoe UI',11))
    field.pack(fill='x')
    label('Model ID')
    model=ttk.Entry(f,font=('Segoe UI',11))
    current = 'gpt-6.3-astra'
    if read(profile).startswith(marker.encode()):
        current = tomllib.loads(profile.read_text(encoding='utf-8-sig')).get('model',current)
    model.insert(0,current)
    model.pack(fill='x')
    label('Test sends one short prompt to Aban. Your key is protected by Windows DPAPI. When using Aban, prompts and code go to api.aban.ai.')
    status=tk.StringVar(value=str(home))
    results=queue.Queue()
    def finish():
        if results.empty():
            w.after(150,finish)
            return
        ok,message=results.get()
        status.set(message)
        if ok: field.delete(0,'end')
        for widget in controls: widget.configure(state='normal')
        w.protocol('WM_DELETE_WINDOW',w.destroy)
    def run(remove=False,check=False):
        if remove and not messagebox.askyesno('Remove Aban','Remove the managed profile and stored key?'): return
        status.set('Working… Please wait.')
        for widget in controls: widget.configure(state='disabled')
        w.protocol('WM_DELETE_WINDOW',lambda:None)
        threading.Thread(target=worker,args=(field.get().strip(),model.get().strip(),remove,check)).start()
        w.after(150,finish)
    def worker(key,model_id,remove,check):
        def error(message): results.put((False,message))
        try:
            if not key and not remove and vault.is_file() and read(profile).startswith(marker.encode()):
                key=json.loads(win32crypt.CryptUnprotectData(vault.read_bytes(),None,None,None,1)[1])[0]
            if check and not key.startswith('sk-aban-'):
                raise ValueError('Enter your Aban key.')
            result = test_tools(key,model_id) if check else setup(key,model_id,remove)
            results.put((True,result))
        except urllib.error.HTTPError as e:
            error('HTTP '+str(e.code)+'  •  Check your key, model and subscription.')
        except (ValueError,OSError,subprocess.TimeoutExpired) as e:
            error(str(e)[:200])
        except Exception as e:
            error(type(e).__name__+'  •  Check Windows account and file access.')
    ttk.Button(f,text='Test tools only (2 prompts, no installation)',command=lambda:run(check=True)).pack(fill='x')
    ttk.Button(f,text='Test and install  /  Update key',command=run).pack(fill='x',ipady=6,pady=8)
    ttk.Button(f,text='Remove Aban',command=lambda:run(True)).pack(anchor='w')
    ttk.Label(f,textvariable=status,foreground='#076960',wraplength=460,font=('Segoe UI',10)).pack(anchor='w',pady=10)
    controls=[c for c in f.winfo_children() if isinstance(c,(ttk.Button,ttk.Entry))]
    w.mainloop()

if __name__=='__main__':
    if not getattr(sys,'frozen',False): sys.exit('Build with PyInstaller before running.')
    main()

