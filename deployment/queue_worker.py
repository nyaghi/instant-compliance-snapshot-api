"""Lab supervisor for isolated master tasks and durable claims.

The supervisor, not a client HTTP timeout, owns task termination. Each task runs
in a process tree that is killed and reaped before its reservation is released.
Linux uses a private process group, Windows uses a kill-on-close Job Object.
No customer browser/profile is opened; master uses its own headless browsers.
"""
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from collections import Counter, deque
from psycopg import DataError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def process_running(pid):
    if os.name == 'nt':
        import win32api, win32process, win32con, pywintypes
        try: handle = win32api.OpenProcess(win32con.PROCESS_QUERY_INFORMATION, False, pid)
        except pywintypes.error as exc:
            if exc.winerror == 87: return False
            raise
        try: return win32process.GetExitCodeProcess(handle) == win32con.STILL_ACTIVE
        finally: handle.Close()
    try: return Path(f'/proc/{pid}/stat').read_text().rsplit(') ',1)[1].split()[0] not in ('Z','X')
    except FileNotFoundError: return False


def group_running(group):
    for path in Path('/proc').glob('[0-9]*/stat'):
        try:
            fields = path.read_text().rsplit(') ',1)[1].split()
            if int(fields[2]) == group and fields[0] not in ('Z','X'): return True
        except (FileNotFoundError, ProcessLookupError): pass
    return False


class ProcessTree:
    def __init__(self, command, input_data, directory, env=None):
        self.log = (Path(directory)/'task.log').open('wb')
        self.handle = None
        if os.name == 'nt':
            # pywin32 is a lab-only Windows dependency. Suspended launch prevents
            # children escaping assignment to the kill-on-close Job Object.
            import win32api, win32con, win32job, win32process
            self.handle = win32job.CreateJobObject(None, '')
            limits = win32job.QueryInformationJobObject(self.handle, win32job.JobObjectExtendedLimitInformation)
            limits['BasicLimitInformation']['LimitFlags'] = win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            win32job.SetInformationJobObject(self.handle, win32job.JobObjectExtendedLimitInformation, limits)
            # Input is a private bounded file opened by a small bootstrap, avoiding
            # inheritable pipe handles leaking to Chromium descendants.
            path = Path(directory)/'input.json'
            path.write_text(json.dumps(input_data), encoding='utf-8')
            bootstrap = "import sys,runpy;sys.stdin=open(sys.argv.pop(1),encoding='utf-8');sys.argv=sys.argv[1:];runpy.run_path(sys.argv[0],run_name='__main__')"
            args = [command[0], '-c', bootstrap, str(path), *command[1:]]
            startup = win32process.STARTUPINFO()
            hp, ht, pid, _ = win32process.CreateProcess(None, subprocess.list2cmdline(args), None, None, False,
                    win32con.CREATE_SUSPENDED | win32con.CREATE_NO_WINDOW, env, str(ROOT), startup)
            try:
                win32job.AssignProcessToJobObject(self.handle, hp)
                win32process.ResumeThread(ht)
            except BaseException:
                win32process.TerminateProcess(hp, 1)
                raise
            finally: ht.Close()
            self.process, self.pid = hp, pid
        else:
            self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=self.log, stderr=self.log,
                                            cwd=ROOT, env=env, start_new_session=True)
            self.pid = self.process.pid
            self.process.stdin.write(json.dumps(input_data).encode())
            self.process.stdin.close()

    def poll(self):
        if os.name != 'nt': return self.process.poll()
        import win32process, win32con
        value = win32process.GetExitCodeProcess(self.process)
        return None if value == win32con.STILL_ACTIVE else value

    def stop(self):
        if self.log.closed: return
        if os.name == 'nt':
            import win32job, win32event
            win32job.TerminateJobObject(self.handle, 1)
            if win32event.WaitForSingleObject(self.process, 10000) != win32event.WAIT_OBJECT_0:
                raise RuntimeError('Task termination not confirmed')
            # Active-process accounting verifies descendants, not just the parent.
            end = time.monotonic()+10
            while win32job.QueryInformationJobObject(self.handle, win32job.JobObjectBasicAccountingInformation)['ActiveProcesses']:
                if time.monotonic() >= end: raise RuntimeError('Task descendants still alive')
                time.sleep(.05)
            self.process.Close(); self.handle.Close()
        else:
            try: os.killpg(self.pid, signal.SIGKILL)
            except ProcessLookupError: pass
            self.process.wait(timeout=10)
            end = time.monotonic()+10
            while group_running(self.pid):
                if time.monotonic() >= end: raise RuntimeError('Task descendants still alive')
                time.sleep(.05)
        self.log.close()


class ForkProcessTree:
    """Linux only: reuse imports, never an organization process or browser."""
    def __init__(self, input_data, output, directory, env, target=None):
        import multiprocessing
        from deployment.queue_engine import forked_main
        if not sys.platform.startswith('linux'):
            raise RuntimeError('Warm task isolation requires Linux')
        ctx=multiprocessing.get_context('forkserver')
        ctx.set_forkserver_preload(['deployment.engine_preload'])
        reader, writer=ctx.Pipe(duplex=True)
        self.stopped=False
        self.process=ctx.Process(target=target or forked_main,
            args=(input_data,str(output),str(Path(directory)/'task.log'),writer,os.getpid(),env))
        try:
            self.process.start();self.pid=self.process.pid;writer.close()
            if not reader.poll(8) or reader.recv()!=self.pid or os.getpgid(self.pid)!=self.pid:
                raise RuntimeError('Task did not confirm private process-group readiness')
            reader.send('accepted')
        except BaseException:
            # Before readiness it may still share the forkserver's group.
            # Kill only the child until its independent group is established.
            try:
                if self.process.pid:
                    if os.getpgid(self.process.pid)==self.process.pid: os.killpg(self.process.pid,signal.SIGKILL)
                    else: self.process.kill()
            except ProcessLookupError: pass
            if self.process.pid:
                self.process.join(10)
                if self.process.is_alive(): raise RuntimeError('Failed warm child still alive')
            self.process.close()
            raise
        finally:
            reader.close();writer.close()

    def poll(self): return self.process.exitcode

    def stop(self):
        if self.stopped:return
        try: os.killpg(self.pid,signal.SIGKILL)
        except ProcessLookupError:pass
        self.process.join(10)
        if self.process.is_alive():raise RuntimeError('Warm task termination not confirmed')
        end=time.monotonic()+10
        while group_running(self.pid):
            if time.monotonic()>=end:raise RuntimeError('Warm task descendants still alive')
            time.sleep(.05)
        self.process.close();self.stopped=True


class ResourceAdmission:
    """Lab-only launch pacing; existing tasks always retain their reservations.

    Extra slots are usable only with cgroup CPU/memory evidence. Missing metrics
    retain the original eight-slot ceiling; they never imply unlimited capacity.
    """
    def __init__(self, root=Path('/sys/fs/cgroup'), clock=time.monotonic):
        self.root, self.clock = root, clock
        self.previous = None
        self.samples = deque(maxlen=12)
        self.cpu_fraction = None
        self.cpu_window_seconds = 0
        self.last_launch = float('-inf')
        self.launches_since_sample = 0
        self.snapshot = {}

    def limit(self, configured, used):
        now = self.clock()
        # The old unconditional quarter-second delay consumed substantial idle
        # launch time even for warmed, lightweight HTTP/file tasks. Accelerate
        # only on recent measured headroom, at most two launches per sample.
        # CPU/memory thresholds, physical slots and registry caps do not change.
        pacing = (.1 if self.cpu_fraction is not None and self.cpu_fraction < .7
                  and self.previous is not None and now-self.previous[0] <= .5
                  and self.launches_since_sample < 2 else .25)
        if now-self.last_launch < pacing:
            self.snapshot['reason'] = 'launch_pacing'
            return used
        try:
            quota, period = (self.root/'cpu.max').read_text().split()
            cores = int(quota)/int(period)
            if cores <= 0: raise ValueError('Invalid CPU allocation')
            counters = dict(line.split() for line in (self.root/'cpu.stat').read_text().splitlines())
            cpu = int(counters['usage_usec'])/1_000_000
            memory = int((self.root/'memory.current').read_text())
            maximum = int((self.root/'memory.max').read_text())
            if not 0 <= memory <= maximum or maximum <= 0: raise ValueError('Invalid memory allocation')
            previous = self.previous
            # A sub-250ms poll reuses the last completed observation. Previously
            # only the counter update was bounded, so the ratio still used tiny
            # intervals. Smooth measured CPU over at most two seconds, keeping
            # the same pressure threshold and conservative warm-up ceiling.
            if previous is None or cpu < previous[1] or now-previous[0] > 3:
                self.samples.clear()
                self.samples.append((now,cpu))
                self.previous = (now,cpu)
                self.launches_since_sample = 0
                self.cpu_fraction, self.cpu_window_seconds = None, 0
            elif now-previous[0] >= .25:
                self.samples.append((now,cpu))
                self.previous = (now,cpu)
                self.launches_since_sample = 0
                while len(self.samples)>1 and now-self.samples[0][0]>2:
                    self.samples.popleft()
                first = self.samples[0]
                self.cpu_window_seconds = now-first[0]
                self.cpu_fraction = ((cpu-first[1])/self.cpu_window_seconds/cores
                    if self.cpu_window_seconds>=.25 else None)
            utilization = self.cpu_fraction
            self.snapshot = {'cpu_fraction': utilization, 'memory_bytes':memory,
                'cpu_window_seconds': self.cpu_window_seconds,
                'memory_limit_bytes':maximum,'configured_slots':configured,'reason':'available'}
            # Leave space for a new master process and its browser, if required.
            if memory + 384*1024*1024 > .85*maximum:
                self.snapshot['reason']='memory_headroom'
                return used
            if utilization is not None and utilization >= .85:
                self.snapshot['reason']='cpu_pressure'
                return used
            if utilization is None:
                self.snapshot['reason']='cpu_warmup'
                return min(configured,8)
            return configured
        except (OSError, ValueError, KeyError, ZeroDivisionError):
            self.previous = None
            self.samples.clear()
            self.cpu_fraction = None
            self.snapshot={'reason':'metrics_unavailable','configured_slots':configured}
            return min(configured,8)

    def launched(self):
        self.last_launch=self.clock()
        self.launches_since_sample += 1


def task_environment(settings):
    trial = None
    if settings.get('CE_FINAL_FOUR_TRIAL') == '1' or settings.get('CE_PERMANENT_STAGING') == '1':
        from deployment.lab_identity import trial_identity
        trial = trial_identity(settings)
        if not trial:
            raise RuntimeError('Refusing state work outside the isolated 29.2 release identity')
    child_env = dict(settings)
    for key in ('CE_LAB_DATABASE_URL','CE_TEST_DATABASE_URL','RENDER_API_KEY'):
        child_env.pop(key,None)
    child_env['CE_LAB_DURABLE_QUEUE']='0'
    if trial:
        child_env['CE_FINAL_FOUR_CHILD']='1'
    return child_env


def warm_task_engine(version, settings):
    """Confirm a clean fork template before advertising worker capacity."""
    from deployment.queue_engine import warm_ready_main
    with tempfile.TemporaryDirectory(prefix='cc-lab-warm-ready-') as directory:
        output=Path(directory)/'ready.json'
        tree=ForkProcessTree({'version':version},output,directory,
                             task_environment(settings),target=warm_ready_main)
        try:
            end=time.monotonic()+15
            while not output.is_file() and tree.poll() is None:
                if time.monotonic()>=end:raise RuntimeError('Engine readiness timed out')
                time.sleep(.05)
            proof=json.loads(output.read_text(encoding='utf-8'))
            if proof.get('version')!=version or proof.get('ready') is not True:
                raise RuntimeError('Engine readiness was not confirmed')
            return proof
        finally:
            tree.stop()  # The readiness child owns no queued job or source permit.


def log_failure_trace(r, error):
    """Keep bounded passive FL step evidence after task cleanup, never secrets."""
    from deployment.workflow_observation import recover_failed_trace
    recover_failed_trace(r,error)
    log_transport_failure(r, error)
    log_browser_failure(r,error)
    if not error or r['job']['state']!='FL':return
    try:
        path=r['output'].with_suffix('.trace.json')
        if not path.is_file() or path.stat().st_size>65536:return
        raw=json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(raw,list):return
        events=[]
        for row in raw[-64:]:
            if not isinstance(row,dict):continue
            event={k:v for k,v in row.items() if k in {'seconds','status','request_id'}
                   and isinstance(v,(int,float))}
            for key in ('event','method','resource_type','exception_type','failure'):
                value=row.get(key)
                if isinstance(value,str) and re.fullmatch(r'[A-Za-z0-9_:.-]{1,100}',value):event[key]=value
            if row.get('result_status') in {'Current', 'Upcoming Filing', 'Delinquent',
                    'Not Registered', 'Not registered', 'Delinquent/Non-compliant', 'Not Found', 'Site Not Reachable', 'Unable to Confirm',
                    'Unable to Verify', 'Unknown', 'Suspended', 'Revoked',
                    'Closed / Withdrawn / Canceled', 'other'}:
                event['result_status'] = row['result_status']
            # This trace observes only the public Florida registry document.
            # Omit all arbitrary text, queries, headers, bodies and credentials.
            if row.get('host')=='csapp.fdacs.gov':
                event['host']=row['host']
                if row.get('path') in {
                    '/CSPublicApp/CheckACharity/CheckACharity.aspx',
                    '/CSPublicApp/BusinessSearch/BusinessSearch.aspx'}:event['path']=row['path']
            events.append(event)
        print('CC_LAB_TASK_FAILURE_DIAGNOSTICS '+json.dumps({'job':r['job']['id'],
            'state':'FL','error':error,'events':events}),flush=True)
    except Exception:
        pass  # Diagnostics cannot interfere with termination or result fencing.


def log_transport_failure(r, error):
    """Preserve fixed-label HTTP timing after the isolated MI/NJ task is reaped."""
    if not error or r['job']['state'] not in {'MI', 'NJ', 'WI', 'ME'}: return
    try:
        path = r['output'].with_suffix('.transport.json')
        if not path.is_file() or path.stat().st_size > 65536: return
        raw = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(raw, list): return
        allowed = {'route': {'disclaimer', 'search', 'results', 'configuration', 'verification', 'query', 'registration', 'details', 'reader'},
                   'event': {'http_start', 'http_headers', 'http_complete', 'http_exception', 'http_body_exception'},
                   'method': {'GET', 'POST'}}
        events = []
        for row in raw[-64:]:
            if not isinstance(row, dict): continue
            clean = {k: v for k, v in row.items() if k in {'seconds', 'status', 'request_id'} and isinstance(v, (float, int))}
            for key, choices in allowed.items():
                if isinstance(row.get(key), str) and row[key] in choices: clean[key] = row[key]
            events.append(clean)
        print('CC_LAB_TASK_FAILURE_DIAGNOSTICS ' + json.dumps({'job': r['job']['id'],
              'state': r['job']['state'], 'error': error, 'events': events}), flush=True)
    except Exception:
        pass


def log_browser_failure(r,error):
    """Keep bounded fixed NY event labels when the task deadline kills its child."""
    if not error or r['job']['state']!='NY':return
    try:
        path=r['output'].with_suffix('.browser.json')
        if not path.is_file() or path.stat().st_size>65536:return
        raw=json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(raw,list):return
        events=[]
        for row in raw[-64:]:
            if not isinstance(row,dict):continue
            clean={k:v for k,v in row.items() if k in {'seconds','status','request_id'} and isinstance(v,(int,float))}
            for key,allowed in {'event':{'browser_start','browser_headers','browser_complete','browser_failed'},
                    'route':{'navigation','static_asset','verification','search','details'},
                    'failure':{'net::ERR_FAILED', 'net::ERR_ABORTED', 'net::ERR_TIMED_OUT',
                        'net::ERR_CONNECTION_RESET', 'net::ERR_CONNECTION_CLOSED',
                        'net::ERR_NAME_NOT_RESOLVED', 'net::ERR_HTTP2_PROTOCOL_ERROR',
                        'net::ERR_BLOCKED_BY_CLIENT', 'net::ERR_INTERNET_DISCONNECTED'}}.items():
                if isinstance(row.get(key),str) and row[key] in allowed:clean[key]=row[key]
            events.append(clean)
        print('CC_LAB_TASK_FAILURE_DIAGNOSTICS '+json.dumps({'job':r['job']['id'],'state':'NY','error':error,'events':events}),flush=True)
    except Exception:pass


class AdmissionWindow:
    """Constant-size observations; never make scheduling decisions."""
    def __init__(self, now):
        self.started = self.last = now
        self.reason = 'starting'
        self.seconds = Counter()
        self.counts = Counter()
        self.had_work = False

    def observe(self, reason, now, had_work=False):
        self.seconds[self.reason] += max(0, now-self.last)
        self.last, self.reason = now, reason
        self.counts[reason] += 1
        self.had_work |= had_work

    def snapshot(self, now):
        seconds = self.seconds.copy()
        seconds[self.reason] += max(0, now-self.last)
        return {'window_seconds': max(0, now-self.started),
            'seconds_by_reason': dict(seconds), 'counts_by_reason': dict(self.counts)}

    def reset(self, now):
        self.started = self.last = now
        self.seconds.clear(); self.counts.clear(); self.had_work = False


class EmptyClaimBackoff:
    """Pace empty queue claims without slowing supervision of active processes."""
    def __init__(self, phase=0.5):
        self.cap = 0.5 + 0.25 * min(1.0, max(0.0, phase))
        self.delay = 0.0
        self.next_attempt = 0.0

    def ready(self, now):
        return now >= self.next_attempt

    def observe(self, found, now):
        if found:
            self.reset()
        else:
            self.delay = min(self.cap, max(0.1, self.delay * 2))
            self.next_attempt = now + self.delay

    def reset(self):
        self.delay = self.next_attempt = 0.0


class Supervisor:
    def __init__(self, queue, version, slots=8, command=None, env=None):
        self.queue, self.version, self.slots = queue, version, slots
        self.id = os.environ.get('RENDER_INSTANCE_ID', 'local')+'-'+uuid.uuid4().hex
        self.command = command or [sys.executable, str(ROOT/'deployment/queue_engine.py')]
        self.env = env
        settings=os.environ if env is None else env
        self.browser_pool = None
        self.browser_pool_temp = None
        if (settings.get('CE_LAB_BROWSER_POOL_SIZE', '0') != '0' and sys.platform.startswith('linux')
                and self.command == [sys.executable, str(ROOT/'deployment/queue_engine.py')]):
            from deployment.browser_pool import BrowserPool
            self.browser_pool_temp = tempfile.TemporaryDirectory(prefix='cc-lab-worker-browsers-')
            self.browser_pool = BrowserPool(Path(self.browser_pool_temp.name)/('cc-lab-browser-'+uuid.uuid4().hex),
                int(settings['CE_LAB_BROWSER_POOL_SIZE']), version, env=dict(settings))
        self.admission = ResourceAdmission() if settings.get('CE_LAB_RESOURCE_ADMISSION') == '1' else None
        self.stop_event = threading.Event()
        self.active = {}
        self.claim_backoff = EmptyClaimBackoff(int(self.id[-8:], 16) / 0xffffffff)
        self.observations = AdmissionWindow(time.monotonic())
        self.warm_ready = None
        try:
            if (settings.get('CE_LAB_WARM_ENGINE')=='1' and sys.platform.startswith('linux')
                    and self.command==[sys.executable,str(ROOT/'deployment/queue_engine.py')]):
                self.warm_ready=warm_task_engine(version,settings)
            from deployment.runtime_build import build_identity
            self.queue.register_worker(self.id, version, slots, build={
                'supervisor': build_identity(), 'warm_engine': self.warm_ready})
        except BaseException:
            if self.browser_pool:self.browser_pool.close()
            if self.browser_pool_temp:self.browser_pool_temp.cleanup()
            raise

    def stop(self): self.stop_event.set()

    def collect_discovery_progress(self, r):
        if r['job']['state'] != '@discovery' or r.get('stop_reason'): return
        try:
            evidence = json.loads(r['output'].with_suffix('.sources.json').read_text(encoding='utf-8'))
            if (evidence.get('id') != r['job']['id'] or evidence.get('token') != r['job']['token']
                    or not isinstance(evidence.get('completed'), list)): return
            completed = evidence['completed']
            if completed == r.get('released_sources'): return
            if self.queue.release_discovery_sources(self.id, r['job']['id'], r['job']['token'], completed):
                r['released_sources'] = completed
        except Exception:
            # Progress is optional. A missing file or failed queue update keeps
            # reservations held; the normal heartbeat/termination rules apply.
            return

    def run(self):
        last_heartbeat = time.monotonic()
        next_heartbeat = 0
        try:
            while not self.stop_event.is_set():
                now = time.monotonic()
                if now >= next_heartbeat:
                    try:
                        observed = self.observations.snapshot(now) if self.observations.had_work else None
                        self.observations.observe('heartbeat_transaction',now,bool(self.active))
                        allowed = self.queue.heartbeat(self.id, [(j, r['job']['token']) for j, r in self.active.items()],
                            observation=observed)
                        self.observations.reset(now)
                        last_heartbeat = time.monotonic()
                        for ident, r in self.active.items():
                            if ident not in allowed: r['stop_reason'] = 'LEASE_OR_WORKFLOW_STOP'
                    except Exception:
                        # Cannot renew => stop locally well before the 20s lease.
                        if time.monotonic()-last_heartbeat >= 8:
                            for r in self.active.values(): r['stop_reason'] = 'QUEUE_CONNECTION_LOST'
                    next_heartbeat = time.monotonic()+3
                for ident, r in list(self.active.items()):
                    if r.get('terminated'): continue
                    output_ready = r['output'].is_file()
                    exited = r['tree'].poll() is not None
                    if time.monotonic() >= r['deadline']: r['stop_reason'] = 'TASK_TIME_LIMIT'
                    if not output_ready and not exited and time.monotonic() >= r.get('next_source_progress', 0):
                        self.collect_discovery_progress(r)
                        r['next_source_progress'] = time.monotonic()+3
                    if output_ready or exited or r.get('stop_reason'):
                        result, error = None, r.get('stop_reason')
                        if output_ready and not error:
                            try: result = json.loads(r['output'].read_text(encoding='utf-8'))
                            except (ValueError, OSError): error = 'INVALID_WORKER_OUTPUT'
                        if result is None and not error: error = 'WORKER_TASK_FAILED'
                        r['tree'].stop()  # Must succeed before releasing capacity.
                        log_failure_trace(r,error)
                        if error == 'TASK_TIME_LIMIT' and r['job']['state'] == 'OR':
                            from deployment.or_reachability import unavailable_result, task_allowance
                            result = unavailable_result(r['job']['payload'], r['job']['version'],
                                                        'OR_SOURCE_TIME_LIMIT', elapsed=task_allowance(r['job']))
                            error = None  # Terminal source result after actual process-tree cleanup.
                        if self.browser_pool:
                            self.observations.observe('browser_cleanup', time.monotonic(), True)
                            self.browser_pool.release(r['owner'])
                        r['terminated'] = True
                        r['result'],r['error'] = result,error
                self.persist_terminated()
                used = sum(r['job']['weight'] for r in self.active.values())
                ceiling = self.admission.limit(self.slots,used) if self.admission else self.slots
                reason = ('physical_slots' if used >= self.slots else
                    (self.admission.snapshot.get('reason', 'available') if self.admission else 'available'))
                if used < ceiling and not self.claim_backoff.ready(time.monotonic()):
                    reason = 'claim_backoff'
                self.observations.observe(reason, time.monotonic(), bool(self.active))
                if used < ceiling and time.monotonic()-last_heartbeat < 8 and self.claim_backoff.ready(time.monotonic()):
                    claim_started = time.monotonic()
                    self.observations.observe('claim_transaction', claim_started, bool(self.active))
                    try: job = self.queue.claim(self.id,slot_limit=ceiling,
                        admission_evidence=dict(self.admission.snapshot) if self.admission else None)
                    except Exception:
                        job = None
                        self.observations.observe('claim_error', time.monotonic(), bool(self.active))
                    else:
                        self.observations.observe('launch' if job else 'no_eligible_job', time.monotonic(), bool(self.active) or bool(job))
                    self.claim_backoff.observe(bool(job), time.monotonic())
                    if job:
                        temp = tempfile.TemporaryDirectory(prefix='cc-lab-task-')
                        output = Path(temp.name)/'result.json'
                        owner = Path(temp.name)/'browser-owner.json'
                        try:
                            from deployment.or_reachability import task_allowance
                            deadline = claim_started+task_allowance(job)
                            child_job = {**job, 'run_seconds': max(0, deadline-time.monotonic()),
                                         '_deadline_monotonic': deadline}
                            child_env = task_environment(os.environ if self.env is None else self.env)
                            if self.browser_pool:
                                child_env.update(self.browser_pool.owner(owner, job['token'], job['id']))
                            if (child_env.get('CE_LAB_WARM_ENGINE')=='1' and sys.platform.startswith('linux')
                                    and self.command==[sys.executable,str(ROOT/'deployment/queue_engine.py')]):
                                tree = ForkProcessTree(child_job,output,temp.name,child_env)
                            else:
                                tree = ProcessTree([*self.command, str(output)], child_job, temp.name, child_env)
                            self.active[job['id']] = dict(job=job, tree=tree, temp=temp, output=output,
                                                        deadline=deadline, owner=owner)
                            if self.admission:self.admission.launched()
                        except Exception:
                            if self.browser_pool and owner.exists():self.browser_pool.release(owner)
                            self.queue.complete(self.id, job['id'], job['token'], error='WORKER_START_FAILED')
                            temp.cleanup()
                        continue
                self.stop_event.wait(.1 if self.active else .5)
        finally:
            all_stopped = True
            for r in self.active.values():
                try:
                    if not r.get('terminated'): r['tree'].stop()
                    if self.browser_pool:self.browser_pool.release(r['owner'])
                    r['temp'].cleanup()
                except Exception: all_stopped = False
            if self.browser_pool:
                try:self.browser_pool.close()
                except Exception:all_stopped=False
            if self.browser_pool_temp and all_stopped:self.browser_pool_temp.cleanup()
            if all_stopped:
                # Requeues only after actual local process-tree termination.
                self.queue.confirm_worker_stopped(self.id, 'Supervisor shutdown: all owned process trees terminated and reaped')

    def persist_terminated(self):
        # A batch contains only process trees already stopped and reaped above.
        # Failed commits keep their physical/source reservations for retry.
        ready=[(ident,r) for ident,r in self.active.items() if r.get('terminated')]
        if not ready:return
        from deployment.state_snapshots import persist_worker_result
        for ident,r in ready:
            if not r.get('snapshots_archived'):
                r['result']=persist_worker_result(self.queue,r['result'],r['job'])
                r['snapshots_archived']=True
        completions=[(ident,r['job']['token'],r['result'],r['error']) for ident,r in ready]
        try:self.queue.complete_many(self.id,completions)
        except (ValueError, DataError):
            # One invalid output must not prevent independent valid completions.
            saved=[]
            for ident,r in ready:
                try:
                    try:self.queue.complete(self.id,ident,r['job']['token'],r['result'],r['error'])
                    except (ValueError, DataError):self.queue.complete(self.id,ident,r['job']['token'],error='WORKER_RESULT_REJECTED')
                except Exception:continue
                saved.append((ident,r))
            ready=saved
        except Exception:return
        for ident,r in ready:
            r['temp'].cleanup();del self.active[ident]
        if ready:
            self.claim_backoff.reset()


def main():
    from deployment.performance_lab import validate_environment
    from deployment.durable_queue import Queue
    validate_environment(os.environ)
    queue = Queue(os.environ['CE_LAB_DATABASE_URL'], ny_enabled=os.environ.get('CE_LAB_NY_BROWSER') == '1')
    supervisor = Supervisor(queue, os.environ['CE_APP_VERSION'], int(os.environ.get('CE_LAB_WORKER_SLOTS', '8')))
    for sig in (signal.SIGINT, signal.SIGTERM): signal.signal(sig, lambda *args: supervisor.stop())
    try: supervisor.run()
    finally: queue.close()


if __name__ == '__main__': main()
