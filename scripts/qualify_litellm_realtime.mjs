// Use the disposable Core + Gateway fixture started for this test.
import assert from 'node:assert/strict';
import { randomUUID } from 'node:crypto';
import { createRequire } from 'node:module';
import { performance } from 'node:perf_hooks';
import { setTimeout as delay } from 'node:timers/promises';

const origin = 'http://127.0.0.1:19416';
const workspaceName = 'Synthetic Voice QA';
const email = `voice-qa-${randomUUID()}@example.com`;
const password = `VoiceQa!${randomUUID()}`;
const apiKey = process.env.VOICE_QA_PROVIDER_KEY;
assert.ok(apiKey?.startsWith('sk-fixture-'), 'Supply a synthetic provider key.');

async function post(path, body, headers = {}) {
  const response = await fetch(origin + '/api' + path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...headers },
    body: JSON.stringify(body),
  });
  assert.ok(response.ok, `${path} returned HTTP ${response.status}`);
  return response.json();
}

const account = await post('/auth/signup', {
  email, password, name: 'Voice QA', workspaceName,
});
const headers = {
  Authorization: `Bearer ${account.access_token}`,
  'X-Integral-Scope': `ws:${account.workspace.id}`,
};
const connection = await post('/users/me/model-connections', {
  provider: 'openai', name: 'Synthetic OpenAI', api_key: apiKey,
}, headers);
const chatProfile = await post('/users/me/model-profiles', {
  connection_id: connection.id, name: 'Synthetic chat profile', model: 'gpt-4.1',
}, headers);
await post('/users/me/model-profiles/activate', { id: chatProfile.id }, headers);
const voice = await post('/users/me/realtime-voice-configuration', {
  mode: 'provider', connection_id: connection.id, model: 'gpt-realtime', revision: 0,
}, headers);
assert.equal(voice.effective_model, 'gpt-realtime');

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_PACKAGE_PATH || 'playwright');
const browser = await chromium.launch({
  executablePath: process.env.CHROME_PATH || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream', '--mute-audio'],
});

try {
  const context = await browser.newContext({ permissions: ['microphone'] });
  await context.route('**/*', route => {
    return new URL(route.request().url()).origin === origin ? route.continue() : route.abort();
  });
  await context.addInitScript(() => {
    // Observe scheduled PCM from the actual browser audio playback code.
    window.fixtureAudio = { schedules: 0 };
    const connect = AudioNode.prototype.connect;
    const speakers = new WeakSet();
    AudioNode.prototype.connect = function (destination, ...args) {
      if (this instanceof AudioBufferSourceNode && destination instanceof AudioDestinationNode) {
        speakers.add(this);
      }
      return connect.call(this, destination, ...args);
    };
    const start = AudioBufferSourceNode.prototype.start;
    AudioBufferSourceNode.prototype.start = function (...args) {
      if (speakers.has(this) && this.buffer?.sampleRate === 24000) {
        window.fixtureAudio.schedules += 1;
      }
      return start.apply(this, args);
    };
  });

  const page = await context.newPage();
  let readyAt;
  let boundThread;
  let micFrames = 0;
  let audioAt;
  const received = new Set();
  page.on('websocket', socket => {
    if (new URL(socket.url()).pathname !== '/ws/native-voice') return;
    socket.on('framesent', ({ payload }) => {
      if (Buffer.isBuffer(payload) && payload.length > 0) micFrames += 1;
    });
    socket.on('framereceived', ({ payload }) => {
      if (Buffer.isBuffer(payload)) {
        audioAt ??= performance.now();
        return;
      }
      const frame = JSON.parse(payload);
      received.add(frame.type);
      if (frame.type === 'ready') {
        readyAt = performance.now();
        boundThread = frame.thread_id;
      }
    });
  });

  await page.goto(origin + '/login');
  await page.locator('input[type=email]').fill(email);
  await page.locator('input[type=password]').fill(password);
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  const switcher = page.getByRole('button', { name: /Switch workspace/ });
  await switcher.waitFor();
  if (!(await switcher.getAttribute('aria-label')).includes(workspaceName)) {
    await switcher.click();
    await page.getByRole('option').filter({ hasText: workspaceName }).click();
  }
  const selectedWorkspace = page.getByRole('button', {
    name: `Switch workspace (currently ${workspaceName})`, exact: true,
  });
  await selectedWorkspace.waitFor();
  await page.goto(origin + '/agent');
  await selectedWorkspace.waitFor();
  const fresh = page.getByRole('button', { name: 'New conversation', exact: true });
  const show = page.getByRole('button', { name: 'Show conversations', exact: true });
  if (!await fresh.isVisible() && !await show.isVisible()) {
    const chat = page.getByRole('button', { name: /^(open chat|open assistant|chat)$/i }).first();
    if (await chat.isVisible()) await chat.click();
  }
  await Promise.race([fresh.waitFor(), show.waitFor()]);
  if (!await fresh.isVisible()) await show.click();
  await fresh.click();

  const start = page.getByRole('button', { name: 'Start voice call', exact: true });
  const end = page.getByRole('button', { name: 'End call', exact: true });
  await start.waitFor();
  const startAt = performance.now();
  await start.click();
  await end.waitFor();
  await page.waitForFunction(() => window.fixtureAudio.schedules > 0);
  assert.ok(boundThread && audioAt && readyAt, 'Core opened an authenticated voice thread and relayed PCM.');
  for (let attempts = 0; attempts < 40 && !received.has('flush') && !received.has('flush_ordinary'); attempts += 1) await delay(50);
  assert.ok(received.has('flush') || received.has('flush_ordinary'), 'Provider speech-start interrupted Core playback.');
  assert.ok(micFrames > 0, 'The browser sent microphone frames.');
  await page.getByRole('button', { name: 'Mute microphone', exact: true }).click();
  const unmute = page.getByRole('button', { name: 'Unmute microphone', exact: true });
  await unmute.waitFor();
  await unmute.click();
  await page.getByRole('button', { name: 'Mute microphone', exact: true }).waitFor();
  await end.click();
  await start.waitFor();
  console.log(JSON.stringify({
    signedIn: true,
    threadBound: true,
    playbackScheduled: true,
    microphoneFramesSent: micFrames,
    muteAndEnd: true,
    interruptionObserved: true,
    readyMs: Math.round(readyAt - startAt),
    firstAudioFrameMs: Math.round(audioAt - startAt),
  }));
} finally {
  await browser.close();
}
