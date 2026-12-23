/**
 * Tests for the Owner column of the RAMSES RF UI panel: a device that is
 * not a gateway gets a list when there is something to choose or correct.
 */

import {
  afterEach,
  beforeEach,
  describe,
  expect,
  jest,
  test,
} from '@jest/globals';

import '../../custom_components/ramses_extras/features/ramses_rf_ui/frontend/ramses-rf-ui-panel.js';

const CTL = '01:145038';

const panelWith = (row, data = {}) => {
  const Panel = customElements.get('ramses-rf-ui-panel');
  const panel = new Panel();
  panel._tab = 'devices';
  panel._hass = { states: {}, devices: {}, entities: {} };
  panel._data = {
    scan_enabled: true,
    accepted: { hgi: true, controller: true },
    owner: 'me',
    root_owner: 'me',
    owners: ['me'],
    devices: [{ device_id: CTL, status: 'accepted', in_schema: true, ...row }],
    ...data,
  };
  return panel;
};

const ownerCell = (row, data) => {
  const panel = panelWith(row, data);
  const box = document.createElement('div');
  box.innerHTML = panel._ownerCell(panel._data.devices[0], null);
  return box;
};

/** The names in the list and the one selected, or null without a list. */
const listOf = (box) => {
  const select = box.querySelector('select[data-set-owner]');
  return (
    select && {
      names: [...select.options].filter((o) => !o.disabled).map((o) => o.value),
      picked: select.value,
    }
  );
};

describe('Owner column', () => {
  test.each([CTL, '04:056057', '10:054321'])(
    '%s with the only owner is plain text',
    (device_id) => {
      const box = ownerCell({ device_id, schema_owner: 'me' });
      expect(listOf(box)).toBeNull();
      expect(box.textContent).toBe('me');
    }
  );

  test.each([CTL, '04:056057', '10:054321'])(
    '%s with an owner that is no gateway owner gets a list with it',
    (device_id) => {
      const box = ownerCell({ device_id, schema_owner: 'old' });
      expect(listOf(box)).toEqual({ names: ['me', 'old'], picked: 'old' });
    }
  );

  test('an accepted device without an owner gets a list, nothing picked', () => {
    const box = ownerCell({ schema_owner: null });
    expect(listOf(box)).toEqual({ names: ['me'], picked: '' });
    expect(box.querySelector('option[disabled]').textContent).toBe('–');
  });

  test('no list for a new device without an owner: Accept sets it', () => {
    expect(listOf(ownerCell({ status: 'new', schema_owner: null }))).toBeNull();
  });

  test('no list while no gateway is accepted, or outside the schema', () => {
    const gate = { accepted: { hgi: false } };
    expect(listOf(ownerCell({ schema_owner: 'old' }, gate))).toBeNull();
    expect(listOf(ownerCell({ in_schema: false }))).toBeNull();
  });

  test('several gateway owners: a list, as before', () => {
    const owners = ['me', 'neighbour'];
    const box = ownerCell({ schema_owner: 'me' }, { owners });
    expect(listOf(box)).toEqual({ names: owners, picked: 'me' });
  });

  test('a gateway keeps its text box', () => {
    const box = ownerCell({ device_id: '18:006402', schema_owner: 'old' });
    expect(listOf(box)).toBeNull();
    expect(box.querySelector('input[data-owner-edit]').value).toBe('old');
  });

  test('picking a name saves it on the device', async () => {
    const panel = panelWith({ schema_owner: null });
    panel._saveOwner = jest.fn(async () => {});
    panel._load = jest.fn(async () => {});
    // The shared setup mocks the shadow root: use a real element.
    const root = document.createElement('div');
    panel.shadowRoot = root;
    root.getElementById = (id) => root.querySelector(`#${id}`);
    panel._render();
    const select = root.querySelector('[data-set-owner]');
    select.value = 'me';
    select.dispatchEvent(new Event('change'));
    await new Promise((resolve) => setTimeout(resolve));
    expect(panel._saveOwner).toHaveBeenCalledWith(CTL, 'me');
    expect(panel._ownerFixed.has(CTL)).toBe(true);
  });
});

describe('Heads-up after an owner is corrected', () => {
  const noteOf = (row, picked = false) => {
    const panel = panelWith({ schema_owner: 'me', ...row });
    if (picked) panel._ownerFixed.add(row.device_id ?? CTL);
    return panel._ownerFixedNote();
  };

  test('names a device with the right owner that is still removed', () => {
    const note = noteOf({ status: 'removed' });
    expect(note).toContain(CTL);
    expect(note).toContain('Sync topology');
    expect(note).toContain('Do not press Accept or Discard');
    expect(note).toContain('press <b>Dismiss</b>');
  });

  test('stays while it is new, only when its owner was picked here', () => {
    expect(noteOf({ status: 'new' }, true)).toContain(CTL);
    expect(noteOf({ status: 'new' })).toBe('');
  });

  test.each([
    ['accepted again', { status: 'accepted' }],
    ['of another owner', { status: 'removed', schema_owner: 'neighbour' }],
    ['not in the schema', { status: 'removed', in_schema: false }],
    ['a gateway', { status: 'removed', device_id: '18:006402' }],
  ])('not for a device that is %s', (_, row) => {
    expect(noteOf(row, true)).toBe('');
  });

  test('is on the page, above the devices', () => {
    const panel = panelWith({ schema_owner: 'me', status: 'removed' });
    const root = document.createElement('div');
    panel.shadowRoot = root;
    root.getElementById = (id) => root.querySelector(`#${id}`);
    panel._render();
    expect(root.querySelector('.heads-up').textContent).toContain(CTL);
  });
});

describe('Dismissing the heads-up', () => {
  const TRV = '04:056057';
  const KEY = 'ramses_cc.owner_note_dismissed';
  const row = (device_id, more = {}) => ({
    device_id,
    status: 'removed',
    in_schema: true,
    schema_owner: 'me',
    ...more,
  });
  const original = Object.getOwnPropertyDescriptor(globalThis, 'localStorage');
  let saved;

  beforeEach(() => {
    saved = {};
    Object.defineProperty(globalThis, 'localStorage', {
      configurable: true,
      value: {
        getItem: (key) => saved[key] ?? null,
        setItem: (key, value) => {
          saved[key] = value;
        },
      },
    });
  });
  afterEach(() => {
    Object.defineProperty(globalThis, 'localStorage', original);
  });

  /** A new panel (as after a page reload) that loaded these devices. */
  const loaded = async (...devices) => {
    const panel = panelWith({});
    const data = { ...panel._data, devices };
    panel._render = jest.fn();
    panel._hass.callWS = jest.fn(async ({ type }) =>
      type.endsWith('discovery/devices') ? data : { systems: [] }
    );
    await panel._load();
    return panel;
  };

  test('the button hides it', () => {
    const panel = panelWith({ schema_owner: 'me', status: 'removed' });
    const root = document.createElement('div');
    panel.shadowRoot = root;
    root.getElementById = (id) => root.querySelector(`#${id}`);
    panel._render();
    root.querySelector('[data-dismiss-owner-note]').click();
    expect(root.querySelector('.heads-up')).toBeNull();
  });

  test('stays hidden after a page reload', async () => {
    (await loaded(row(CTL)))._dismissOwnerNote();
    expect((await loaded(row(CTL)))._ownerFixedNote()).toBe('');
  });

  test('shows again for another device, and names only that one', async () => {
    (await loaded(row(CTL)))._dismissOwnerNote();
    const note = (await loaded(row(CTL), row(TRV)))._ownerFixedNote();
    expect(note).toContain(TRV);
    expect(note).not.toContain(CTL);
  });

  test.each([
    ['accepted', { status: 'accepted' }],
    ["another owner's", { schema_owner: 'neighbour' }],
  ])('shows again for a device that was %s in between', async (_, more) => {
    (await loaded(row(CTL)))._dismissOwnerNote();
    await loaded(row(CTL, more));
    expect((await loaded(row(CTL)))._ownerFixedNote()).toContain(CTL);
  });

  test('a list without the device, as in a reload, forgets nothing', async () => {
    (await loaded(row(CTL)))._dismissOwnerNote();
    await loaded();
    expect((await loaded(row(CTL)))._ownerFixedNote()).toBe('');
  });

  test('anything else in the storage is ignored', async () => {
    for (const bad of ['{', '{"a":1}', 'null']) {
      saved[KEY] = bad;
      expect((await loaded(row(CTL)))._ownerFixedNote()).toContain(CTL);
    }
  });
});
