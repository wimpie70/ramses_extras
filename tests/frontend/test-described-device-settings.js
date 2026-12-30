/**
 * Tests for the reusable backend-described device-settings renderer.
 */

import { describe, expect, jest, test } from '@jest/globals';

import {
  displayData,
  fieldOfSetting,
  mountDescribedDeviceSettings,
  storedData,
} from '../../custom_components/ramses_extras/framework/www/described-device-settings.js';

const settings = [
  {
    key: 'delay',
    name: 'Delay',
    default: 1500,
    minimum: 0,
    maximum: 5000,
    factor: 1000,
    step: 0.1,
    unit: 's',
  },
  {
    key: 'speed',
    name: 'Speed',
    default: 'medium',
    choices: [
      ['low', 'Low'],
      ['medium', 'Medium'],
    ],
  },
  { key: 'enabled', name: 'Enabled', default: false },
];

describe('described device settings', () => {
  test('converts between stored values and the units that are shown', () => {
    expect(displayData(settings, { delay: 2250, speed: 'low', enabled: true })).toEqual({
      delay: 2.25,
      speed: 'low',
      enabled: true,
    });
    expect(storedData(settings, { delay: 1.25, speed: 'medium', enabled: false })).toEqual({
      delay: 1250,
      speed: 'medium',
      enabled: false,
    });
  });

  test('builds Home Assistant form fields from backend descriptions', () => {
    expect(fieldOfSetting(settings[0]).selector.number).toMatchObject({
      min: 0,
      max: 5,
      step: 0.1,
      unit_of_measurement: 's',
    });
    expect(fieldOfSetting(settings[1]).selector.select.options).toEqual([
      { value: 'low', label: 'Low' },
      { value: 'medium', label: 'Medium' },
    ]);
    expect(fieldOfSetting(settings[2]).selector).toEqual({ boolean: {} });
  });

  test('reports complete raw section values when a form changes', () => {
    const slot = document.createElement('div');
    const onChange = jest.fn();
    const [form] = mountDescribedDeviceSettings(slot, {
      hass: { localize: (key) => key },
      sections: [
        {
          id: 'temp_control',
          title: 'Temperature Control',
          settings,
          values: { delay: 1500, speed: 'low', enabled: true },
        },
      ],
      onChange,
    });

    form.dispatchEvent(
      new CustomEvent('value-changed', {
        detail: { value: { delay: 1.5, speed: 'low', enabled: false } },
      })
    );

    expect(onChange).toHaveBeenCalledWith('temp_control', {
      delay: 1500,
      speed: 'low',
      enabled: false,
    });
    expect(slot.querySelector('[data-section="temp_control"] h3').textContent).toBe(
      'Temperature Control'
    );
  });
});
