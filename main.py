import json
import signal
import subprocess
from subprocess import DEVNULL
from http.server import BaseHTTPRequestHandler, HTTPServer
import os
import math
import sys
import tempfile


STATE_FILE = 'json_data.json'
PLAYBACK_ACTIONS = ('shader', 'image', 'video', 'youtube', 'game')


def report_error(message):
    # Only fixed messages: never paths, URLs, request bodies or exception text.
    print('Transparent: ' + message, file=sys.stderr)


def media_files(directory, suffix, category):
    try:
        return [file for file in os.listdir(directory) if file.endswith(suffix)]
    except OSError:
        report_error(category + ' media directory unavailable')
        return []


class ControlError(Exception):
    """Expected control failure; messages must contain no user data."""

home_dir = "/home/adam"

shader_exe = home_dir + "/kms-glsl/glsl"
shader_dir = home_dir + "/Shaders"
shader_list = media_files(shader_dir, '.glsl', 'shader')

image_dir = home_dir + "/Pictures"
image_list = media_files(image_dir, '.jpg', 'image')

video_dir = home_dir + "/Videos"
video_list = media_files(video_dir, '.mp4', 'video')

game_exe = home_dir + "/dosbox-staging/build/dosbox"
game_dir = home_dir + "/Games"
game_list = [
    "PRINCE/PRINCE.BAT --set machine=cga_mono",
    "CAT.EXE --set machine=cga_mono",
    "CAT.EXE --set machine=cga_mono",
    "ST1/SR.EXE",
    "ST2/SR.EXE",
    "ANOTHER/ANOTHER.EXE",
    "LND/LND.EXE --set machine=cga_mono",
    "VOLFIED/VOLFIED.EXE --set machine=cga_mono",
    "NC551/NC.EXE --set machine=cga_mono",
    "Nascar/nascar.exe",
    "NC551/NC.EXE",
    "UGH/UGH.EXE",
    "Stunts/STUNTS.COM",
    "DIGGER.EXE",
    "MortalKombat2/mk2.exe",
    "NeedForSpeed/nfs.bat",
    "PrinceOfPersia1.3/prince.exe ",
    "PrinceOfPersia2TheShadowAndTheFlame/prince.exe",
    "StuntCarRacer/car.exe",
    "SystemShock/sshock.exe",
    "TIM/TIM.EXE",
    "Vikings/vikings.exe"
]

command_list = [
"",
    "",
    "autotype -w 30 -p 0.1 esc n k enter",
    "autotype -p 1 enter , , , , , , , , , 1 enter esc , q o l , , , d",
    "autotype -p 1 , enter enter , , , , , , , , , , enter enter esc , q o l , , , d",
    "autotype -w 1 -p 1 , 3 , right right right enter , right right right enter , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , , c enter",
    "",
    "",
    "","","","","","",""
    ,"",
    "",
    "",
    "",
    "",
    "",
    ""
]


# Server settings
host = ''
port = 8765
server_address = (host, port)


# Transparent class
class Transparent:

    running_process = None

    def __init__(self):
        self.state_save_failed = False
        self.stop_timeout = 5.0
        try:
            timeout = float(os.environ.get('TRANSPARENT_STOP_TIMEOUT', '5'))
            if not math.isfinite(timeout) or not 0 < timeout <= 300:
                raise ValueError
            self.stop_timeout = timeout
        except ValueError:
            report_error('invalid stop timeout; using 5 seconds')

    @staticmethod
    def valid_request(json_data):
        if not isinstance(json_data, dict):
            return False
        action = json_data.get('action')
        name = json_data.get('name')
        if not isinstance(action, str) or not isinstance(name, str):
            return False

        media_lists = {'shader': shader_list, 'image': image_list,
                       'video': video_list, 'game': game_list}
        if action == 'get':
            return name in media_lists
        if action in media_lists:
            return name in media_lists[action]
        if action == 'youtube':
            return bool(name.strip())
        return action in ('kill', 'shutdown')

    def evaluate(self, json_data):
        # Reject invalid requests before stopping media or touching state.
        if not self.valid_request(json_data):
            return False
        self.state_save_failed = False
        if 'action' in json_data and 'name' in json_data:
            action = json_data['action']
            name = json_data['name']
            param1 = False

            if 'param1' in json_data:
                param1 = json_data['param1']

            if action == 'get':
                return self.getList(name)

            elif action == 'shutdown':
                return self.shutdown()

            if not self.kill_process():
                raise ControlError('media stop failed; no new player started')

            if action == 'kill':
                # result = Transparent().kill_process()
                return True

            elif action == 'shader':
                self.start_process([shader_exe, shader_dir + "/" + name])

            elif action == 'video':
                self.start_process(["cvlc", "--no-video-title-show", "--crop=5:4", "-L", video_dir + "/" + name])

            elif action == 'youtube':
                self.start_process(["cvlc", "--no-video-title-show", "--crop=5:4", "-L", "--preferred-resolution=720", "--network-caching=30000", name])

            elif action == 'image':
                self.start_process(["sudo", "fbi", "-T", "2", "-a", image_dir + "/" + name])

            elif action == 'game':
                command_index = game_list.index(name)
                substring_to_remove = " --set machine=cga_mono"

                if substring_to_remove in name:
                    machine = "cga_mono"
                    name = name.replace(substring_to_remove, "")
                else:
                    machine = "default"

                command = command_list[command_index]

                self.start_process([game_exe, "-c", "\"" + command + "\"", game_dir + "/" + name, "--set", "machine=" + machine])

            else:
                return False

            # Persistence failure must not lose an already started process.
            self.state_save_failed = not self.save_state(json_data)
            return True

    def start_process(self, args):
        try:
            self.running_process = subprocess.Popen(args, stdout=DEVNULL, stderr=DEVNULL)
        except OSError:
            raise ControlError('media process could not be started') from None

    @staticmethod
    def save_state(json_data):
        try:
            serialized = json.dumps(json_data)
        except (TypeError, ValueError):
            report_error('last media could not be serialized')
            return False
        temporary_path = None
        try:
            with tempfile.NamedTemporaryFile(
                    mode='w', encoding='utf-8', dir=os.path.dirname(os.path.abspath(STATE_FILE)),
                    prefix='.json_data-', suffix='.tmp', delete=False) as f:
                temporary_path = f.name
                f.write(serialized)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temporary_path, STATE_FILE)
            temporary_path = None
            return True
        except OSError:
            report_error('last media could not be saved; previous state kept')
            return False
        finally:
            if temporary_path is not None:
                try:
                    os.unlink(temporary_path)
                except FileNotFoundError:
                    pass
                except OSError:
                    report_error('temporary state file cleanup failed')

    @staticmethod
    def getList(name):
        if name == 'shader':
            return shader_list
        elif name == 'image':
            return image_list
        elif name == 'video':
            return video_list
        elif name == 'game':
            return game_list

    def process_pid(self):
        process = self.running_process
        if process is None:
            return 0
        if process.poll() is not None:
            self.running_process = None
            return 0
        return process.pid

    def kill_process(self):
        process = self.running_process
        if process is None:
            return True
        try:
            if process.poll() is not None:
                self.running_process = None
                return True
            try:
                os.kill(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                # It may have exited between poll and SIGTERM; still verify it.
                pass
            if process.wait(timeout=self.stop_timeout) is None:
                report_error('media exit not confirmed')
                return False
        except subprocess.TimeoutExpired:
            report_error('media stop timed out; process still tracked')
            return False
        except OSError:
            report_error('media stop failed; process still tracked')
            return False
        self.running_process = None
        return True

    @staticmethod
    def shutdown():
        print("shutdown? ")
        try:
            subprocess.Popen(["sudo", "poweroff"], stdout=DEVNULL, stderr=DEVNULL)
        except OSError:
            raise ControlError('shutdown command could not be started') from None
        return True


class RequestHandler(BaseHTTPRequestHandler):

    # Requests contain action/name metadata, never uploaded media.
    max_request_bytes = 64 * 1024

    def respond(self, text, code=200, warning=None):
        self.send_response(code)
        self.send_header('Content-type', 'application/json')
        self.end_headers()
        response = {'response': text}
        if warning is not None:
            response['warning'] = warning
        self.wfile.write(bytes(json.dumps(response, sort_keys=True, indent=4), "utf8"))

    # GET method
    def do_GET(self):
        try:
            pid = myTransparent.process_pid()
        except OSError:
            report_error('media status could not be checked')
            self.respond('Error', 500)
            return
        self.respond(pid)

    # POST method
    def do_POST(self):
        lengths = self.headers.get_all('Content-Length', [])
        if len(lengths) != 1 or self.headers.get('Transfer-Encoding') is not None:
            self.reject_request()
            return
        length_text = lengths[0].strip()
        if not length_text or any(c not in '0123456789' for c in length_text):
            self.reject_request()
            return
        try:
            content_length = int(length_text)
        except ValueError:
            self.reject_request()
            return
        if content_length <= 0:
            self.reject_request()
            return
        if content_length > self.max_request_bytes:
            self.reject_request(413)
            return

        post_data = self.rfile.read(content_length)
        if len(post_data) != content_length:
            self.reject_request()
            return
        try:
            json_data = json.loads(post_data.decode('utf-8'))
        except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
            self.reject_request()
            return

        try:
            resp = myTransparent.evaluate(json_data)
        except ControlError as error:
            report_error(str(error))
            self.respond('Error', 500)
            return

        if resp is not False and resp is not None:
            print(resp)
            self.respond(resp, warning='state_save_failed' if myTransparent.state_save_failed else None)
        else:
            self.reject_request()

    def reject_request(self, code=400):
        # Do not reuse a connection with a rejected or unread request body.
        self.close_connection = True
        self.respond("Error", code)


# Create an HTTP server with the defined handler
httpd = HTTPServer(server_address, RequestHandler)
myTransparent = Transparent()


def startup_media():
    mode = os.environ.get('TRANSPARENT_STARTUP_MODE', 'last')
    if mode == 'last':
        try:
            with open(STATE_FILE, 'r', encoding='utf-8') as f:
                json_data = json.load(f)
        except FileNotFoundError:
            report_error('no saved media; waiting for a control request')
            return
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, RecursionError):
            report_error('saved media could not be read; waiting for a control request')
            return
    elif mode == 'default':
        json_data = {'action': os.environ.get('TRANSPARENT_DEFAULT_ACTION'),
                     'name': os.environ.get('TRANSPARENT_DEFAULT_NAME')}
    else:
        report_error('invalid startup mode; waiting for a control request')
        return

    if not myTransparent.valid_request(json_data) or json_data['action'] not in PLAYBACK_ACTIONS:
        report_error('invalid or unavailable startup media; waiting for a control request')
        return
    action = json_data['action']
    media_directories = {'shader': shader_dir, 'image': image_dir, 'video': video_dir}
    if action in media_directories:
        path = os.path.join(media_directories[action], json_data['name'])
        if not os.path.isfile(path) or not os.access(path, os.R_OK):
            report_error('startup media file unavailable; waiting for a control request')
            return
    elif action == 'game':
        # DOSBox interprets the unchanged game argument; check its media root only.
        if not os.path.isdir(game_dir) or not os.access(game_dir, os.R_OK | os.X_OK):
            report_error('startup game directory unavailable; waiting for a control request')
            return
    try:
        myTransparent.evaluate(json_data)
    except ControlError as error:
        report_error(str(error))


def main():
    print(f'Starting server on {host}:{port}')
    startup_media()

    httpd.serve_forever()


if __name__ == "__main__":
    main()
