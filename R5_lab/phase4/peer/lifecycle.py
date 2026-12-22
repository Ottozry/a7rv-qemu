"""Closed QMP socket pair. No listener or external control interface."""
from pathlib import Path
import json
import socket
import subprocess as sp
import time

class Lifecycle:
    """Offer pause/resume to the matching local viewer. No arbitrary QMP command."""
    def __init__(self,path):
        self.path=Path(path)
        self.rx=b''
        self.ready=False
        self.paused=False
        self.pending=None
        self.last_key=None
        self.at=time.monotonic()
        self.manual=False
        self.enabled=False
        self.stream=None
        self.started=0
    def mark(self,s):
        with (self.path/'power.tsv').open('a') as f:
            f.write('%.3f\t%s\n'%(time.monotonic()-self.started,s))
    def start(self,args,target):
        self.started=time.monotonic()
        self.stream,control=socket.socketpair()
        with control:
            fd=control.fileno()
            args+=['-chardev',f'socket,id=standby,fd={fd}','-object','monitor-qmp,id=power_control,chardev=standby']
            process=sp.Popen(args,pass_fds=(fd,),stdin=sp.DEVNULL,stdout=target,stderr=sp.STDOUT)
        self.stream.setblocking(False)
        self.mark('started')
        return process
    def send(self,command):
        if command not in ('qmp_capabilities','stop','cont'):raise ValueError(command)
        self.stream.sendall(json.dumps({'execute':command,'id':command}).encode('ascii')+b'\r\n')
        self.pending=command
    def handle(self,line):
        if not line.strip():return
        msg=json.loads(line)
        if 'QMP' in msg:self.send('qmp_capabilities')
        if 'error' in msg:
            self.mark('control error')
            raise RuntimeError(str(msg['error']))
        if 'return' not in msg or msg.get('id')!=self.pending:return
        done=self.pending
        self.pending=None
        if done=='qmp_capabilities':
            self.ready=True
            self.mark('ready')
        elif done=='stop':
            self.paused=True
            self.mark('paused')
        elif done=='cont':
            self.paused=False
            self.mark('running')
    def tick(self):
        while True:
            try:data=self.stream.recv(8192)
            except BlockingIOError:break
            except (BrokenPipeError,ConnectionResetError):return
            if not data:return
            self.rx+=data
            while b'\n' in self.rx:
                line,self.rx=self.rx.split(b'\n',1)
                self.handle(line)
        if not self.ready:return
        now=time.monotonic()
        # Do not suspend boot. The viewer arms the idle guard only after
        # seeing the first non-transparent scanout. File size changes are
        # physical key requests, never generated background input.
        if not self.enabled:
            if not (self.path/'displayed').is_file():return
            self.enabled=True
            self.at=now
        if (self.path/'stop').exists():return
        key=(self.path/'keys.in').stat().st_size
        awake=(self.path/'resume')
        if key!=self.last_key or awake.exists():
            self.at=now
            self.last_key=key
            if awake.exists():awake.unlink(missing_ok=True)
        manual=(self.path/'pause').exists()
        if self.manual and not manual:self.at=now
        self.manual=manual
        desired=manual or (now-self.at>=36 and not (self.path/'continuous').is_file())
        if self.pending is None and self.paused!=desired:
            self.send('stop' if desired else 'cont')
    def close(self):
        if self.stream:self.stream.close()
