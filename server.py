"""A loopback-only personal web app. Start with Python or the supplied Docker Compose."""
import argparse
import io
import json
import mimetypes
from pathlib import Path
import re
import threading
import time
import urllib.parse
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import core
import exporter
import review_engine
import audio_engine as audio
audio.load_saved_keys()
from audio_queue import AudioQueue
QUEUE=AudioQueue()
from game_rules import LAYOUTS
from image_assets import cached_image,preview_manifest

REQUEST_ERRORS={}

def requests_list():
    result=[]
    for d in (core.DATA/'requests').iterdir():
        if not (d/'request.json').exists():continue
        try:
            info=core.request_info(d.name);info['error']=REQUEST_ERRORS.get(d.name);info['runner']=__import__('runner_status').info(d);result.append(info)
        except (ValueError,OSError):continue
    return sorted(result,key=lambda x:(core.DATA/'requests'/x['id']).stat().st_mtime,reverse=True)[:30]

def watch_requests(stop):
    while not stop.wait(3):
        for d in (core.DATA/'requests').iterdir():
            try:
                with core.LOCK:
                    if not core.request_pending(d):
                        REQUEST_ERRORS.pop(d.name,None)
                        continue
                    core.load_request(d.name)
                REQUEST_ERRORS.pop(d.name,None)
            except Exception as e:REQUEST_ERRORS[d.name]=str(e) if isinstance(e,core.UserError) else 'The result is incomplete. Run the included validation helper again.'
        __import__('pipeline').tick(QUEUE)

class Handler(BaseHTTPRequestHandler):
    server_version='ActivityStudioWeb/1.21'
    def log_message(self,*args):pass
    def headers_common(self):
        self.send_header('X-Content-Type-Options','nosniff');self.send_header('Referrer-Policy','no-referrer');self.send_header('Cache-Control','no-store')
    def json(self,data,status=200):
        raw=json.dumps(data,ensure_ascii=False).encode();self.send_response(status);self.headers_common();self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Content-Length',str(len(raw)));self.end_headers()
        if self.command!='HEAD':self.wfile.write(raw)
    def raw(self,data,mime='text/html; charset=utf-8'):
        self.send_response(200);self.headers_common();self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(data)));self.end_headers()
        if self.command!='HEAD':self.wfile.write(data)
    def file(self,path):
        path=Path(path)
        if not path.is_file():return self.json({'error':'This file is not available yet.'},404)
        length=path.stat().st_size;start=0;end=length-1;partial=False
        if self.headers.get('Range'):
            m=re.fullmatch(r'bytes=(\d+)-(\d*)',self.headers['Range'])
            if not m:return self.json({'error':'Unsupported file range.'},416)
            start=int(m[1]);end=min(int(m[2]) if m[2] else end,end);partial=True
            if start>end:return self.json({'error':'File range is outside this file.'},416)
        self.send_response(206 if partial else 200);self.headers_common();mime=mimetypes.guess_type(path.name)[0] or 'application/octet-stream';self.send_header('Content-Type',mime);self.send_header('Accept-Ranges','bytes');self.send_header('Content-Length',str(end-start+1))
        if partial:self.send_header('Content-Range',f'bytes {start}-{end}/{length}')
        if path.suffix.lower() in ('.zip','.docx','.txt','.json'):self.send_header('Content-Disposition',"attachment; filename*=UTF-8''"+urllib.parse.quote(path.name))
        self.end_headers()
        if self.command!='HEAD':
            with path.open('rb') as f:
                f.seek(start);remaining=end-start+1
                while remaining:
                    chunk=f.read(min(65536,remaining))
                    if not chunk:break
                    self.wfile.write(chunk);remaining-=len(chunk)
    def check_host(self):
        host=self.headers.get('Host','')
        return bool(re.fullmatch(r'(localhost|127\.0\.0\.1|\[::1\])(?::\d+)?',host,re.I))
    def do_HEAD(self):self.do_GET()
    def do_GET(self):
        if not self.check_host():return self.json({'error':'Open Studio using its configured address.'},403)
        try:
            path=urllib.parse.unquote(urllib.parse.urlsplit(self.path).path)
            transfer=re.fullmatch(r'/api/transfers/download/([a-f0-9]{32})',path)
            if transfer:return self.file(__import__('project_transfer').download(transfer[1]))
            if path=='/api/title-plans':return self.json(__import__('title_generator').listing())
            titles=re.fullmatch(r'/api/title-plans/([a-f0-9]{32})',path)
            if titles:return self.json(__import__('title_generator').detail(titles[1]))
            if path=='/api/batch-updates':return self.json(__import__('batch_updates').listing())
            m=re.fullmatch(r'/api/batch-updates/([a-f0-9]{32})(?:/(prompt|download/(.+)))?',path)
            if m:
                batch=__import__('batch_updates');bid,action,name=m.groups()
                if action and action.startswith('download/'):return self.file(batch.download(bid,name))
                if action=='prompt':return self.json({'prompt':batch.conversion_prompt(bid)})
                record=batch.detail(bid)
                for item in record['items']:item['conversionError']=REQUEST_ERRORS.get(item.get('requestId'))
                return self.json(record)
            m=re.fullmatch(r'/api/projects/([a-f0-9]{32})/qa',path)
            if m:
                root=core.project_dir(m[1]);p=core.read_json(root/'activity.json');qa=__import__('audio_qa');return self.json({'job':qa.public_job(m[1]),'results':qa.results(root,p,core.settings())})
            if path=='/api/audio-queue':return self.json(QUEUE.public())
            if path=='/api/studio-status':return self.json(__import__('studio_status').overview(QUEUE.public()))
            if path=='/api/state':return self.json({'projects':core.list_projects(),'settings':core.settings(),'keys':audio.key_info(),'keyStorage':audio.key_storage_info(),'categories':core.CATEGORIES,'layouts':LAYOUTS,'requests':requests_list(),'queue':QUEUE.public(),'localVoice':__import__('local_tts').availability(),'version':'Web 1.21'})
            m=re.fullmatch(r'/api/projects/([a-f0-9]{32})(/editor)?',path)
            if m:return self.json({**core.snapshot(m[1],editor_only=bool(m[2])),'job':audio.public_job(m[1])})
            m=re.fullmatch(r'/api/projects/([a-f0-9]{32})/reviews(?:/([a-f0-9]{32})(?:/images/(reference_[a-f0-9]{12}\.png))?)?',path)
            if m:
                pid,rid,name=m.groups()
                if not rid:return self.json(review_engine.listing(pid))
                record=review_engine.info(pid,rid)
                if name:
                    if not any(a['file']==name for a in record['attachments']):raise core.UserError('Choose an attached screenshot.')
                    return self.file(review_engine.folder(pid,rid)/name)
                record['error']=REQUEST_ERRORS.get(record.get('requestId'));return self.json(record)
            m=re.fullmatch(r'/api/projects/([a-f0-9]{32})/status',path)
            if m:
                pid=m[1];errors=[]
                for rid,message in REQUEST_ERRORS.copy().items():
                    try:
                        info=core.request_info(rid)
                        if info['brief'].get('OriginProject')==pid or (info.get('imported') or {}).get('id')==pid:errors.append(message)
                    except (OSError,ValueError):continue
                return self.json({'id':pid,'syncToken':core.project_token(pid),'errors':errors,'settings':core.settings(),'desiredAudioProfile':__import__('audio_profiles').profile(core.settings())})
            m=re.fullmatch(r'/api/projects/([a-f0-9]{32})/job',path)
            if m:return self.json({'job':audio.public_job(m[1]),'keys':audio.key_info()})
            m=re.fullmatch(r'/api/requests/([a-f0-9]{32})/download',path)
            if m:
                root=core.DATA/'requests'/m[1];core.request_info(m[1]);memory=io.BytesIO()
                with zipfile.ZipFile(memory,'w',zipfile.ZIP_DEFLATED) as z:
                    for f in root.rglob('*'):
                        if f.is_file() and not f.is_symlink():z.write(f,f.relative_to(root))
                self.send_response(200);self.headers_common();self.send_header('Content-Type','application/zip');self.send_header('Content-Disposition','attachment; filename="Activity-request.zip"');self.send_header('Content-Length',str(memory.tell()));self.end_headers()
                if self.command!='HEAD':self.wfile.write(memory.getvalue())
                return
            m=re.fullmatch(r'/project/([a-f0-9]{32})/preview/(story|exercise)/index.html',path)
            if m:
                root=core.project_dir(m[1]);snap=core.snapshot(m[1]);return self.raw(exporter.player(snap['project'],m[2],root,image_files=preview_manifest(root,len(snap['project']['Scenes']))).encode())
            m=re.fullmatch(r'/project/([a-f0-9]{32})/preview/(story|exercise)/assets/(images|audio)/([A-Za-z0-9_. -]+)',path)
            if m:
                root=core.project_dir(m[1])
                if m[3]=='images':
                    image=re.fullmatch(r'scene_([1-6])\.(png|jpg)',m[4])
                    if not image:return self.json({'error':'Choose a scene image.'},404)
                    if not (root/'images'/f'scene_{image[1]}.png').is_file():return self.json({'error':'This scene image is not available yet.'},404)
                    return self.file(cached_image(root,int(image[1])))
                if m[3]=='audio':
                    p=core.read_json(root/'activity.json');clip=next((c for c in core.clips(p) if c['Name']==m[4]),None)
                    if not clip or core.audio_status(root,clip,core.settings()) not in ('Ready','Original recording'):return self.json({'error':'Generate the current recording before listening.'},404)
                return self.file((__import__('audio_profiles').directory(root) if m[3]=='audio' else root/m[3])/m[4])
            m=re.fullmatch(r'/files/([a-f0-9]{32})/preview-images/scene_([1-6])',path)
            if m:
                root=core.project_dir(m[1])
                if not (root/'images'/f'scene_{m[2]}.png').is_file():return self.json({'error':'This scene image is not available yet.'},404)
                return self.file(cached_image(root,int(m[2])))
            m=re.fullmatch(r'/files/([a-f0-9]{32})/(.+)',path)
            if m:
                root=core.project_dir(m[1]);file=(root/m[2]).resolve()
                if not file.is_relative_to(root.resolve()) or any(x.startswith('.') for x in Path(m[2]).parts):raise core.UserError('Choose a project file.')
                if m[2].startswith('audio/') and '/' not in m[2][6:]:file=__import__('audio_profiles').directory(root)/m[2][6:]
                return self.file(file)
            web=core.BASE/'web';file=(web/('index.html' if path=='/' else path.lstrip('/'))).resolve()
            if not file.is_relative_to(web) or not file.is_file():return self.json({'error':'Page not found.'},404)
            return self.file(file)
        except core.UserError as e:self.json({'error':str(e)},400)
        except (ValueError,FileNotFoundError,KeyError):self.json({'error':'This project or request is incomplete. Reload and try again.'},400)
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):pass
        except Exception:self.json({'error':'The app could not read this item. Your saved files have been kept.'},500)
    def do_POST(self):
        if not self.check_host():return self.json({'error':'Use the configured Studio address.'},403)
        origin=self.headers.get('Origin')
        if self.headers.get('X-Requested-With')!='ActivityStudio' or origin and origin not in ('http://'+self.headers['Host'],'https://'+self.headers['Host']):return self.json({'error':'Reload Activity Studio before making changes.'},403)
        try:
            length=int(self.headers.get('Content-Length','0'))
            path=urllib.parse.urlsplit(self.path).path
            if path=='/api/transfers/import':
                import tempfile
                from project_transfer import MAX_UPLOAD,import_projects
                if not 0<length<=MAX_UPLOAD:raise core.UserError('Choose an Activity Studio transfer ZIP smaller than 2 GB.')
                with tempfile.TemporaryDirectory(dir=core.DATA/'imports') as temporary:
                    upload=Path(temporary)/'project-transfer.zip';remaining=length
                    with upload.open('wb') as target:
                        while remaining:
                            chunk=self.rfile.read(min(1024**2,remaining))
                            if not chunk:raise core.UserError('The upload was interrupted. Try again.')
                            target.write(chunk);remaining-=len(chunk)
                    result=import_projects(upload)
                return self.json(result)
            rise=re.fullmatch(r'/api/batch-updates/([a-f0-9]{32})/rise',path)
            if rise:
                import tempfile
                from rise_recovery import MAX_UPLOAD
                if not 0<length<=MAX_UPLOAD:raise core.UserError('Choose a Rise ZIP or main ZIP smaller than 1 GB.')
                with tempfile.TemporaryDirectory(dir=core.DATA/'imports') as temporary:
                    upload=Path(temporary)/'rise-upload.zip';remaining=length
                    with upload.open('wb') as target:
                        while remaining:
                            chunk=self.rfile.read(min(1024**2,remaining))
                            if not chunk:raise core.UserError('The upload was interrupted. Try again.')
                            target.write(chunk);remaining-=len(chunk)
                    result=__import__('batch_updates').ingest_rise(rise[1],urllib.parse.unquote(self.headers.get('X-File-Name','Rise export.zip')),upload)
                return self.json(result)
            if not 0<length<=core.MAX_UPLOAD:raise core.UserError('Choose a file smaller than 300 MB.')
            raw=self.rfile.read(length)
            if len(raw)!=length:raise core.UserError('The upload was interrupted. Try again.')
            path=urllib.parse.urlsplit(self.path).path
            body={} if self.headers.get('Content-Type','').startswith('application/octet-stream') else json.loads(raw)
            if path=='/api/transfers/export':return self.json(__import__('project_transfer').export_projects(body.get('projects')))
            if path=='/api/title-plans':return self.json(__import__('title_generator').generate())
            titles=re.fullmatch(r'/api/title-plans/([a-f0-9]{32})/create',path)
            if titles:return self.json(__import__('title_generator').create_selected(titles[1],body.get('items'),body.get('levels','Both'),body.get('scenes',0)))
            if path=='/api/batch-updates':return self.json(__import__('batch_updates').create(body.get('title','Older activities')))
            m=re.fullmatch(r'/api/batch-updates/([a-f0-9]{32})/(upload|discover|pair|prepare|queue-audio|check|export)',path)
            if m:
                batch=__import__('batch_updates');bid,action=m.groups()
                if action=='upload':return self.json(batch.upload(bid,self.headers.get('X-Source-Role'),urllib.parse.unquote(self.headers.get('X-File-Name','')),raw))
                if action=='discover':return self.json(batch.discover(bid))
                if action=='pair':return self.json(batch.pair(bid,body.get('story'),body.get('exercise')))
                if action=='prepare':return self.json(batch.prepare(bid,body.get('items'),bool(body.get('runner'))))
                if action=='queue-audio':return self.json(batch.queue_audio(bid,body.get('items'),QUEUE,body.get('voice'),body.get('speed')))
                return self.json(batch.start_work(bid,body.get('items'),action,bool(body.get('draft'))))
            m=re.fullmatch(r'/api/projects/([a-f0-9]{32})/qa/(start|pause|queue)',path)
            if m:
                qa=__import__('audio_qa');pid,action=m.groups()
                if action=='start':return self.json(qa.start(pid))
                if action=='pause':return self.json(qa.pause(pid))
                names=qa.flagged(pid)
                if not names:raise core.UserError('There are no current flagged recordings to re-record.')
                return self.json(QUEUE.add([pid],names=names,force=True))
            m=re.fullmatch(r'/api/projects/([a-f0-9]{32})/audio/keep-existing',path)
            if m:return self.json(__import__('audio_profiles').keep_existing(m[1]))
            m=re.fullmatch(r'/api/projects/([a-f0-9]{32})/audio/confirm-legacy-voice',path)
            if m:return self.json(__import__('audio_profiles').confirm_legacy_voice(m[1],body.get('profileId')))
            if path=='/api/audio-queue/add':return self.json(QUEUE.add(body.get('projects')))
            if path=='/api/audio-queue/pause':return self.json(QUEUE.pause())
            if path=='/api/audio-queue/resume':return self.json(QUEUE.resume())
            if path=='/api/audio-queue/remove':return self.json(QUEUE.remove(body['id']))
            if path=='/api/audio-queue/move':return self.json(QUEUE.move(body['id'],body['direction']))
            m=re.fullmatch(r'/api/requests/([a-f0-9]{32})/runner',path)
            if m:return self.json(__import__('runner_status').enqueue(m[1]))
            if path=='/api/settings':return self.json(core.save_settings(body))
            if path=='/api/keys':return self.json({'keys':audio.set_keys(body.get('text','')),'keyStorage':audio.key_storage_info()})
            if path=='/api/keys/change':return self.json({'keys':audio.change_key(int(body['index']),body['action']),'keyStorage':audio.key_storage_info()})
            if path=='/api/import/zip':return self.json(core.import_zip(raw))
            if path=='/api/import/json':return self.json(core.snapshot(core.create_project(core.parse_activity(body['text']))))
            if path=='/api/import/txt':
                cs=core.parse_map(body['text']);p={'Kind':'audio','Title':str(body.get('title','Imported audio batch'))[:160],'Clips':cs};return self.json(core.snapshot(core.create_project(p)))
            if path=='/api/example':
                p=core.parse_activity(json.dumps(core.schema_example()));return self.json(core.snapshot(core.create_project(p)))
            if path=='/api/requests':
                request=core.prepare_request(body)
                if body.get('run') is True:request['runner']=__import__('runner_status').enqueue(request['id'])
                return self.json(request)
            if path=='/api/audit':return self.json(core.folder_audit(raw))
            m=re.fullmatch(r'/api/requests/([a-f0-9]{32})/load',path)
            if m:
                with core.LOCK:return self.json(core.load_request(m[1]))
            m=re.fullmatch(r'/api/projects/([a-f0-9]{32})/reviews(?:/([a-f0-9]{32})/(save|attachment|remove-attachment|prepare|import))?',path)
            if m:
                pid,rid,action=m.groups()
                if not rid:return self.json(review_engine.save(pid,body))
                if action=='save':return self.json(review_engine.save(pid,body,rid))
                if action=='attachment':return self.json(review_engine.attach(pid,rid,raw,urllib.parse.unquote(self.headers.get('X-File-Name','Screenshot'))))
                if action=='remove-attachment':return self.json(review_engine.remove_attachment(pid,rid,body['file']))
                if action=='prepare':return self.json(review_engine.prepare(pid,rid))
                if action=='import':return self.json(review_engine.import_response(pid,rid,body['text']))
            review=re.fullmatch(r'/api/projects/([a-f0-9]{32})/image/([0-5])/review',path)
            if review:
                return self.json(core.review_image(review[1],int(review[2]),body.get('approved') is True,
                    body.get('revision'),body.get('sourceToken'),editor_only=body.get('editorOnly') is True))
            m=re.fullmatch(r'/api/projects/([a-f0-9]{32})/(save|image/[0-5]|audio/start|audio/pause|audio/zip|export|edit/request|edit/import|images/request|video/request|video/import|video/confirm|exercise/request|exercise/import)',path)
            if not m:return self.json({'error':'This action is not available.'},404)
            pid,action=m.groups();core.project_dir(pid)
            if action=='save':
                return self.json(core.save_project(pid,body['project'],body['revision'],body.get('sourceToken'),
                    editor_only=body.get('editorOnly') is True))
            if action.startswith('image/'):return self.json(core.put_image(pid,int(action.split('/')[1]),raw))
            if action=='edit/import':return self.json(core.import_edit(pid,body['text'],body['revision'],body.get('sourceToken'),body.get('requestId')))
            if action=='edit/request':return self.json(core.prepare_edit(pid))
            if action=='images/request':return self.json(core.prepare_images(pid,body['indices']))
            if action=='exercise/request':return self.json(core.prepare_exercise(pid))
            if action=='exercise/import':return self.json(core.import_exercise(pid,body['text'],body['revision'],body.get('requestId')))
            if action=='video/request':return self.json(core.prepare_video(pid))
            if action=='video/import':return self.json(core.import_video(pid,body['text']))
            if action=='video/confirm':return self.json(core.confirm_video(pid,body['level'],body['revision']))
            if action=='audio/start':return self.json({'job':audio.start_job(pid,body.get('names'),bool(body.get('force')),replace_profile=bool(body.get('replaceProfile')))})
            if action=='audio/pause':return self.json({'job':audio.pause_job(pid)})
            if action=='audio/zip':return self.json(exporter.audio_zip(pid))
            if action=='export':return self.json(exporter.make_export(pid,bool(body.get('draft'))))
        except core.UserError as e:self.json({'error':str(e)},400)
        except (ValueError,KeyError,TypeError):self.json({'error':'This file or response is incomplete. Check its format and try again.'},400)
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):pass
        except Exception:self.json({'error':'This action could not finish. Your saved project was kept; check the file and try again.'},500)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--host',default='127.0.0.1');parser.add_argument('--port',type=int,default=8765);args=parser.parse_args()
    stop=threading.Event();threading.Thread(target=watch_requests,args=(stop,),daemon=True).start();server=ThreadingHTTPServer((args.host,args.port),Handler);server.daemon_threads=True
    print(f'Activity Studio Web: http://localhost:{args.port}',flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:stop.set();QUEUE.close();server.server_close()

if __name__=='__main__':main()
