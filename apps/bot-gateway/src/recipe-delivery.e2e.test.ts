import { describe, expect, it } from 'vitest';
import type { ConsultAnswer } from '@mas/consult';
import type { Recipe } from '@mas/shared';
import type { MainAgentConfig } from './config.js';
import { createLogger } from './logger.js';
import { MainAgentHandler, type AnswerAgent } from './handler.js';
import { RecipeRunner, type RecipeRuntime } from './recipe-runner.js';
import type { BotIdentity, FeishuGatewayClient, MessagePayload } from './feishu/client.js';
import type { NormalisedMessage } from './feishu/normalize.js';

/**
 * Local end-to-end coverage for the recipe branch. `simulate` only drives the
 * consult path, and a real Feishu run needs a person to send a message. This
 * test drives the same handler with a fake runtime and an in-memory client, so
 * every hop except the two human-facing network calls is verifiable offline.
 */

function testConfig(): MainAgentConfig {
  return {
    appId: 'cli_test',
    appSecret: 'secret',
    mode: 'http',
    port: 0,
    verificationToken: undefined,
    encryptKey: undefined,
    groupMode: 'mention',
    allowedChatIds: new Set(),
    allowedOpenIds: new Set(),
    maxAnswerChars: 3400,
    concurrency: 2,
    logLevel: 'error',
    knowledgeRoot: process.cwd(),
    sourcesPath: undefined,
    botOpenId: 'ou_main',
    botName: 'Main',
    messageFormat: 'text',
    ackAfterMs: 0,
    answerTimeoutMs: 1000,
    allowUnverifiedHttp: false,
    sessionDbPath: ':memory:',
    telemetryDbPath: ':memory:',
    telemetryEnabled: false,
    recipeAgentEnabled: true,
  };
}

function recipe(): Recipe {
  return {
    id: 'rec_e2e_1',
    brandId: 'brd_00000000000002',
    title: 'Sunday Press',
    status: 'draft',
    provenance: {
      referenceId: 'ref_1',
      abstractionDistance: 0.62,
      exclusions: [{ element: 'mirror shot', reason: 'creator owns the footage' }],
    },
    hook: { text: 'Mornings should not take an hour.', durationSec: 2, pattern: 'problem-agitation' },
    beats: [
      {
        kind: 'problem',
        durationSec: 6,
        script: 'Grinder. Kettle. Scale.',
        visual: 'Handheld, waist height, three quick cuts.',
      },
      {
        kind: 'mechanism',
        durationSec: 8,
        script: 'One pod, one button.',
        visual: 'Static shot, pod next to machine.',
      },
    ],
    caption: 'One pod, one button, done.',
    hashtags: ['coffee'],
    audio: { direction: 'Dry close voice, no music.', rights: 'original' },
    createdAt: '2026-12-05T00:00:00Z',
    updatedAt: '2026-12-05T00:00:00Z',
  } as Recipe;
}

class FakeClient implements FeishuGatewayClient {
  readonly replies: { messageId: string; payload: MessagePayload }[] = [];
  readonly sends: { chatId: string; payload: MessagePayload }[] = [];

  async getBotIdentity(): Promise<BotIdentity> {
    return { openId: 'ou_main', name: 'Main' };
  }

  async reply(messageId: string, payload: MessagePayload): Promise<void> {
    this.replies.push({ messageId, payload });
  }

  async send(chatId: string, payload: MessagePayload): Promise<void> {
    this.sends.push({ chatId, payload });
  }
}

class FakeAgent implements AnswerAgent {
  readonly questions: string[] = [];
  async answer(question: string): Promise<ConsultAnswer> {
    this.questions.push(question);
    throw new Error('consult path must not run for a recipe message');
  }
}

function message(text: string): NormalisedMessage {
  return {
    eventId: 'ev_recipe_1',
    messageId: 'om_recipe_1',
    chatId: 'oc_recipe_1',
    chatType: 'group',
    senderOpenId: 'ou_sender',
    text,
    addressedToBot: true,
    mentionedOpenIds: ['ou_main'],
    mentionedNames: ['Main'],
  } as NormalisedMessage;
}

describe('recipe delivery, local end to end', () => {
  it('routes a TikTok URL to the recipe runner, acks first, then delivers card and full text', async () => {
    const events: string[] = [];
    const client = new FakeClient();
    const agent = new FakeAgent();
    const runtime: RecipeRuntime = {
      run: async () => {
        events.push('run-start');
        return {
          status: 'succeeded',
          recipeId: 'rec_e2e_1',
          summary: 'hook + 2 beats',
          costUsd: 0.42,
          recipe: recipe(),
        };
      },
    };
    const runner = new RecipeRunner({ runtime, maxQueueDepth: 3 });
    const handler = new MainAgentHandler({
      config: testConfig(),
      client,
      agent,
      identity: { openId: 'ou_main', name: 'Main' },
      logger: createLogger('error'),
      recipeRunner: runner,
    });

    const originalReply = client.reply.bind(client);
    client.reply = async (messageId, payload) => {
      events.push('ack');
      await originalReply(messageId, payload);
    };

    handler.handleMessage(message('拆一条 https://www.tiktok.com/@x/video/1234567890'));
    await handler.drain();

    expect(events).toEqual(['ack', 'run-start']);
    expect(agent.questions).toHaveLength(0);
    expect(client.replies).toHaveLength(1);
    expect(client.sends).toHaveLength(2);
    expect(client.sends[0]?.payload.msgType).toBe('interactive');
    expect(client.sends[1]?.payload.msgType).toBe('text');
    expect(client.sends[0]?.payload.content).toContain('rec_e2e_1');
    expect(client.sends[1]?.payload.content).toContain('One pod, one button.');
  });

  it('delivers the failure reason instead of staying silent when the run fails', async () => {
    const client = new FakeClient();
    const handler = new MainAgentHandler({
      config: testConfig(),
      client,
      agent: new FakeAgent(),
      identity: { openId: 'ou_main', name: 'Main' },
      logger: createLogger('error'),
      recipeRunner: new RecipeRunner({
        runtime: {
          run: async () => ({ status: 'failed', reason: 'budget exhausted', retryable: false }),
        },
        maxQueueDepth: 3,
      }),
    });

    handler.handleMessage(message('/recipe 拆一条没有 URL 的请求'));
    await handler.drain();

    expect(client.sends).toHaveLength(1);
    expect(client.sends[0]?.payload.content).toContain('budget exhausted');
  });
});
