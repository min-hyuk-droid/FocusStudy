"""FocusStudy 실측 실험 안내 창 (교수님 피드백 대응)

1) 30초 유예의 근거: 실제 '잠깐의 확인' 행동과 '사용' 행동이 각각 몇 초인지 시스템으로 잰다 (A)
2) 측정 오차: 정해진 시간(10·20·30·40초)만 들고 있을 때 시스템이 잰 시간과의 차이 (B)
3) 책상 위 휴대폰과 손에 든 휴대폰이 구분되는지 (C)

detect.py(FOCUS_EXPERIMENT=1, FOCUS_LOG=...)를 켠 상태에서 실행한다.
창은 항상 맨 앞에 뜨고, 단계 시작·끝을 신호음으로 알린다. 각 단계의 시작·끝 시각을 markers CSV 로 남긴다.

usage: python guide.py <markers.csv>
조작: 스페이스 = 시작 / 완료,  S = 이 단계 건너뛰기,  Esc = 끝내기
"""
import csv
import sys
import threading
import time
import tkinter as tk

try:
    import winsound
except ImportError:  # Windows 가 아니면 소리 없이
    winsound = None

REST = 8  # 내려놓은 뒤 기다리는 시간: 판정기가 '내려놓음'을 확정하는 5초 + 여유

STEPS = [('C0', 'C', '휴대폰 없음', 'scene', 40, '휴대폰을 주머니나 가방에 넣고\n평소처럼 노트북을 보며 공부 자세로 있으세요'),
         ('C1', 'C', '책상 위 (눕혀 둠)', 'scene', 40, '휴대폰을 노트북 옆 책상 위에 화면이 위로 가게 놓고\n손대지 말고 공부 자세로 있으세요'),
         ('C2', 'C', '책상 위 (세워 둠)', 'scene', 40, '휴대폰을 책상 위에 세워 두고 (물건에 기대어)\n손대지 말고 공부 자세로 있으세요'),
         ('C3', 'C', '책상 위에 둔 채 만지기', 'scene', 40, '휴대폰을 책상에 놓은 채로 들지 말고\n화면을 손가락으로 넘기며 보세요'),
         ('C4', 'C', '손에 들고 보기 (가슴 높이)', 'scene', 40, '휴대폰을 손에 들고 가슴 높이에서\n화면을 보세요'),
         ('C5', 'C', '손에 들고 보기 (낮게)', 'scene', 40, '휴대폰을 손에 들고 책상 가까이 낮게 든 채\n화면을 보세요')]
for i, sec in enumerate([20, 40, 10, 30, 30, 10, 40, 20], 1):
    STEPS.append((f'B{i}', 'B', f'{sec}초 들고 있기', 'timed', sec,
                  f'신호음이 울리면 휴대폰을 가슴 높이로 들고 화면을 보세요\n다음 신호음({sec}초 뒤)이 울리면 화면 밖에 내려놓으세요'))
ACTIONS = {'A1': ('시간 확인', '휴대폰을 들어 잠금화면 시계만 보고\n바로 내려놓으세요'),
           'A2': ('알림 확인', '알림(또는 최근 메시지) 하나를 열어 읽고\n내려놓으세요'),
           'A3': ('짧은 답장', '메시지 하나에 한 줄 답장을 쓰고 (보내지 않아도 됨)\n내려놓으세요'),
           'A4': ('인증번호 확인', '문자함을 열어 숫자를 찾아 확인하는 동작을 하고\n내려놓으세요'),
           'A5': ('딴짓 (SNS·웹)', 'SNS나 웹을 공부 중 딴짓하듯이 둘러보다가\n스스로 그만두고 싶을 때 내려놓으세요')}
for n, key in enumerate(['A1', 'A2', 'A3', 'A4', 'A5', 'A1', 'A2', 'A3', 'A5', 'A1', 'A2', 'A3', 'A4'], 1):
    label, text = ACTIONS[key]
    STEPS.append((f'{key}-{n}', 'A', label, 'free', 0,
                  text + '\n\n(휴대폰을 화면 밖에 내려놓은 뒤 스페이스)'))


def beep(*tones):
    if winsound is None:
        return
    threading.Thread(target=lambda: [winsound.Beep(f, d) for f, d in tones], daemon=True).start()


class Guide:
    def __init__(self, path):
        self.file = open(path, 'w', newline='', encoding='utf-8')
        self.writer = csv.writer(self.file)
        self.writer.writerow(['id', 'group', 'label', 'mode', 'planned_s', 't_start', 't_end', 'skipped'])
        self.root = tk.Tk()
        self.root.title('FocusStudy 실험 안내')
        self.root.attributes('-topmost', True)  # 웹캠 창에 가려지지 않게 항상 맨 앞
        self.root.geometry('760x430+40+40')
        self.root.configure(bg='#FFF8E7')
        font = 'Malgun Gothic'
        self.head = tk.Label(self.root, font=(font, 14), bg='#FFF8E7', fg='#7A7468')
        self.title = tk.Label(self.root, font=(font, 26, 'bold'), bg='#FFF8E7', fg='#17161D')
        self.body = tk.Label(self.root, font=(font, 16), bg='#FFF8E7', fg='#17161D', justify='center')
        self.status = tk.Label(self.root, font=(font, 30, 'bold'), bg='#FFF8E7', fg='#C77800')
        self.foot = tk.Label(self.root, text='스페이스: 시작/완료   S: 건너뛰기   Esc: 끝내기',
                             font=(font, 12), bg='#FFF8E7', fg='#7A7468')
        for w in (self.head, self.title, self.body, self.status):
            w.pack(pady=8)
        self.foot.pack(side='bottom', pady=10)
        self.root.bind('<space>', lambda e: self.on_space())
        self.root.bind('<s>', lambda e: self.skip())
        self.root.bind('<Escape>', lambda e: self.finish())
        self.index = -1
        self.state = 'intro'
        self.t_start = None
        self.timer = None
        self.show_intro()

    def show_intro(self):
        self.head.config(text=f'모두 {len(STEPS)}단계 · 약 {max(1, round(len(STEPS) * 50 / 60))}분')
        self.title.config(text='카메라 확인')
        self.body.config(text='웹캠 화면에 본인만 보이는지 확인하세요\n(뒤쪽에 다른 사람이 없어야 합니다)\n사진·영상은 저장하지 않고 상자 좌표만 기록합니다')
        self.status.config(text='준비되면 스페이스')
        beep((880, 150))

    def step(self):
        return STEPS[self.index]

    def show_ready(self):
        sid, group, label, mode, sec, text = self.step()
        self.state = 'ready'
        self.head.config(text=f'{self.index + 1} / {len(STEPS)}  ·  {sid}')
        self.title.config(text=label)
        self.body.config(text=text)
        self.status.config(text='준비되면 스페이스', fg='#C77800')
        self.root.lift()
        self.root.focus_force()  # 스페이스 키가 이 창으로 오도록
        beep((660, 120))

    def on_space(self):
        if self.state == 'intro':
            self.next()
        elif self.state == 'ready':
            self.start()
        elif self.state == 'running' and self.step()[3] == 'free':
            self.end()

    def next(self):
        self.index += 1
        if self.index >= len(STEPS):
            self.finish()
            return
        self.show_ready()

    def start(self):
        sid, group, label, mode, sec, text = self.step()
        self.state = 'running'
        self.t_start = time.time()
        beep((1200, 250))
        if mode == 'free':
            self.status.config(text='진행 중… 내려놓은 뒤 스페이스', fg='#E0533D')
        else:
            self.countdown(sec)

    def countdown(self, remain):
        if self.state != 'running':
            return
        if remain <= 0:
            self.end()
            return
        word = '들고 있으세요' if self.step()[3] == 'timed' else '그대로 유지'
        self.status.config(text=f'{word}  {remain}', fg='#E0533D')
        self.timer = self.root.after(1000, self.countdown, remain - 1)

    def end(self, skipped=False):
        sid, group, label, mode, sec, text = self.step()
        t_end = time.time()
        self.writer.writerow([sid, group, label, mode, sec, f'{self.t_start or t_end:.3f}', f'{t_end:.3f}', int(skipped)])
        self.file.flush()
        self.state = 'rest'
        beep((520, 200), (520, 200))
        msg = '내려놓으세요' if mode == 'timed' else ('휴대폰을 치우세요' if group == 'C' else '잠시 기다리세요')
        self.rest(REST, msg)

    def rest(self, remain, msg):
        if remain <= 0:
            self.next()
            return
        self.status.config(text=f'{msg}  {remain}', fg='#7A7468')
        self.timer = self.root.after(1000, self.rest, remain - 1, msg)

    def skip(self):
        if self.state in ('ready', 'running'):
            if self.timer:
                self.root.after_cancel(self.timer)
            self.t_start = self.t_start if self.state == 'running' else None
            self.end(skipped=True)

    def finish(self):
        self.file.close()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


if __name__ == '__main__':
    # usage: guide.py [markers.csv] [단계 id ...]   예) guide.py base.csv C1 A1-1 A3-3 A5-5  (ch08 기본 시스템 짧은 실행)
    if len(sys.argv) > 2:
        STEPS[:] = [s for s in STEPS if s[0] in sys.argv[2:]]
    Guide(sys.argv[1] if len(sys.argv) > 1 else 'markers.csv').run()
