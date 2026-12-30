/**
 * The 7-day schedule of a zone or the hot water, without any drawing.
 *
 * A week is `[[[minute, value], ...], ...]`: Monday first, the changes of a
 * day in order. The value is a temperature, or true/false for the hot water.
 * As in the controller, a value holds until the next change, over midnight.
 */

export const DAYS = [
  "Monday",
  "Tuesday",
  "Wednesday",
  "Thursday",
  "Friday",
  "Saturday",
  "Sunday",
];
export const DAY = 24 * 60;
/** An evohome controller has room for this many changes a day. */
export const MAX_CHANGES = 6;
/** The minutes between two times the controller can be set to. */
export const STEP = 10;

const pad = (n) => String(n).padStart(2, "0");
export const clock = (m) => `${pad(Math.floor(m / 60))}:${pad(m % 60)}`;
export const sameWeek = (a, b) => JSON.stringify(a) === JSON.stringify(b);
export const copyOf = (value) => JSON.parse(JSON.stringify(value));

const minutesOf = (text) => {
  const m = String(text).match(/^(\d{1,2}):(\d\d)/);
  const minute = m ? Number(m[1]) * 60 + Number(m[2]) : NaN;
  return minute >= 0 && minute < DAY ? minute : null;
};

/**
 * The week of a schedule of ramses_cc: the attribute, or the answer of the
 * actions that read one, such as `pull_zone_schedule`.
 *
 * @param {*} schedule `[{day_of_week, switchpoints: [{time_of_day,
 *   heat_setpoint | enabled}]}]`, or an object with it as `schedule`.
 * @returns {Array|null} Null when it is not known, or not a full week: then
 *   it is not to be changed either.
 */
export const readSchedule = (schedule) => {
  const list = Array.isArray(schedule) ? schedule : schedule?.schedule;
  if (!Array.isArray(list)) return null;
  const week = DAYS.map(() => null);
  for (const day of list) {
    const points = (day?.switchpoints ?? []).map((p) => [
      minutesOf(p?.time_of_day),
      p?.heat_setpoint ?? p?.enabled,
    ]);
    const known = ([minute, value]) =>
      minute !== null && ["number", "boolean"].includes(typeof value);
    if (!(day?.day_of_week in week) || !points.length || !points.every(known))
      return null;
    week[day.day_of_week] = points.sort((a, b) => a[0] - b[0]);
  }
  return week.every(Boolean) ? week : null;
};

/** The schedule to send for a week: the opposite of `readSchedule`. */
export const writeSchedule = (week) =>
  week.map((points, day) => ({
    day_of_week: day,
    switchpoints: points.map(([minute, value]) => ({
      time_of_day: clock(minute),
      ...(typeof value === "boolean"
        ? { enabled: value }
        : { heat_setpoint: value }),
    })),
  }));

/** The value a day starts with: the last one of the day before. */
export const carried = (week, day) => week[(day + 6) % 7].at(-1)[1];

/**
 * The parts of a day, each with one value.
 *
 * @returns {Array} `{from, to, value, index}`; index -1 is the part before
 *   the first change of the day.
 */
export const partsOf = (week, day) => {
  const points = week[day];
  const parts = points.map(([from, value], index) => ({
    from,
    to: points[index + 1]?.[0] ?? DAY,
    value,
    index,
  }));
  if (points[0][0] > 0)
    parts.unshift({
      from: 0,
      to: points[0][0],
      value: carried(week, day),
      index: -1,
    });
  return parts;
};

export const valueAt = (week, day, minute) =>
  partsOf(week, day).findLast((p) => p.from <= minute).value;

/** The first change after a time: `{day, minute, value}`. */
export const nextChange = (week, day, minute) => {
  const next = week[day].find(([m]) => m > minute);
  if (next) return { day, minute: next[0], value: next[1] };
  const other = (day + 1) % 7;
  return { day: other, minute: week[other][0][0], value: week[other][0][1] };
};

/** This day first, then the days with the same program. */
export const alike = (week, day) => [
  day,
  ...DAYS.map((_, d) => d).filter(
    (d) => d !== day && sameWeek(week[d], week[day]),
  ),
];

/** "Weekdays", "Weekend", "Every day", "Monday" or "Mon, Tue". */
export const daysText = (days) => {
  const sorted = [...days].sort();
  const known = { "01234": "Weekdays", 56: "Weekend", "0123456": "Every day" };
  return (
    known[sorted.join("")] ??
    sorted
      .map((d) => (sorted.length > 1 ? DAYS[d].slice(0, 3) : DAYS[d]))
      .join(", ")
  );
};

/** The weekday (0 is Monday) and minute of the day where the house is. */
export const houseNow = (timeZone, date = new Date()) => {
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat("en-GB", {
      timeZone: timeZone || undefined,
      weekday: "long",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    })
      .formatToParts(date)
      .map(({ type, value }) => [type, value]),
  );
  return {
    day: DAYS.indexOf(parts.weekday),
    minute: Number(parts.hour) * 60 + Number(parts.minute),
  };
};

// ---- Words ---------------------------------------------------------------

/** What can be typed, with what it means: `[text, meaning]`. */
export const EXAMPLES = [
  ["20 all day", "One temperature, for the ticked days"],
  ["21 from 6:30 to 8, else 17", "17° outside these times"],
  [
    "weekdays 21 from 6:30 to 8, 22 from 17 to 22:30, else 17",
    "More times in a day, Monday to Friday",
  ],
  ["weekend 21 from 8 to 23", "Outside it: the lowest temperature you have now"],
  ["fri-sun 19.5 all day", "From Friday to Sunday"],
  ["mon, wed 21 from 17 to 22, else 18", "Only these days"],
  ["every day 21 from 6 to 22, else 16", "All 7 days"],
];
export const WATER_EXAMPLES = [
  ["on from 6 to 7:30", "On at these times, for the ticked days"],
  [
    "weekdays on from 5:30 to 7:30, on from 16:30 to 21",
    "More times in a day, Monday to Friday",
  ],
  ["weekend on from 7 to 10", "Saturday and Sunday"],
  ["on all day", "Always on"],
  ["sunday off all day", "Off on Sunday"],
];

const SHORT = DAYS.map((d) => d.slice(0, 3).toLowerCase());
const DAY_NAME =
  "(mon(?:day)?|tue(?:s(?:day)?)?|wed(?:nesday)?|thu(?:r(?:s(?:day)?)?)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?)s?";

const daysIn = (text) => {
  const all = DAYS.map((_, d) => d);
  if (/\bweek ?days?\b/.test(text)) return all.slice(0, 5);
  if (/\bweek ?ends?\b/.test(text)) return all.slice(5);
  if (/\b(every ?day|all week)\b/.test(text)) return all;
  const range = text.match(
    new RegExp(`\\b${DAY_NAME}\\s*(?:-|to|until)\\s*${DAY_NAME}\\b`),
  );
  if (range) {
    const [from, to] = [range[1], range[2]].map((n) =>
      SHORT.indexOf(n.slice(0, 3)),
    );
    return all.slice(0, ((to - from + 7) % 7) + 1).map((d) => (from + d) % 7);
  }
  const named = [...text.matchAll(new RegExp(`\\b${DAY_NAME}\\b`, "g"))];
  return [...new Set(named.map((m) => SHORT.indexOf(m[1].slice(0, 3))))];
};

/**
 * Read a program in words: "weekdays 21 from 6:30 to 8, else 17", or for the
 * hot water "every day on from 6 to 7:30". One value for the whole day is
 * "20 all day".
 *
 * @param {string} text What the user typed.
 * @param {object} opts {onOff: hot water, min, max: the temperatures the
 *   zone allows, rest: the value for the other times when none is given}.
 * @returns {object} `{days, points}` (no days named: an empty list), or
 *   `{error}` with what is wrong.
 */
export const readWords = (text, { onOff, min = 5, max = 35, rest } = {}) => {
  const words = String(text).toLowerCase();
  const time = "(\\d{1,2})(?:[:.](\\d\\d))?";
  const value = onOff ? "(on)" : "(\\d{1,2}(?:[.,]\\d)?)";
  const found = [
    ...words.matchAll(
      new RegExp(
        `\\b${value}\\s*°?\\s*(?:c\\b)?\\s*from\\s+${time}\\s*(?:-|to|until|till)\\s*${time}`,
        "g",
      ),
    ),
  ];
  const example = onOff
    ? "on from 6 to 7:30"
    : "21 from 6:30 to 8, else 17";
  const degrees = (v) => Number(v.replace(",", "."));
  const any = onOff ? "(on|off)" : "(\\d{1,2}(?:[.,]\\d)?)";
  const whole = "(?:all|the whole) day(?: long)?";
  const allDay = words.match(
    new RegExp(
      `\\b${any}\\s*°?\\s*(?:c\\b)?\\s*${whole}\\b|\\b${whole}\\s+(?:at\\s+)?${any}(?![\\d:])`,
    ),
  );
  const always = allDay?.[1] ?? allDay?.[2];
  if (!found.length && !always)
    return { error: `I could not read a time in that. Try: ${example}` };
  const parts = found
    .map((m) => ({
      value: onOff ? true : degrees(m[1]),
      from: Number(m[2]) * 60 + Number(m[3] ?? 0),
      to: Number(m[4]) * 60 + Number(m[5] ?? 0),
    }))
    .sort((a, b) => a.from - b.from);
  if (
    parts.some((p) => p.to > DAY || p.to <= p.from || p.from % STEP || p.to % STEP)
  )
    return {
      error: `Times go from 0:00 to 24:00, in steps of ${STEP} minutes, and end after they start.`,
    };
  if (parts.some((p, i) => i && p.from < parts[i - 1].to))
    return { error: "These times overlap." };
  const other = words.match(
    /\b(?:else|rest|otherwise)\s*(?:at\s*)?(\d{1,2}(?:[.,]\d)?)/,
  );
  // With other times too, "all day" is for the rest of the day.
  const between = onOff
    ? always === "on"
    : other || always
      ? degrees(other?.[1] ?? always)
      : rest;
  const fits = (v) => onOff || (v >= min && v <= max && (v * 2) % 1 === 0);
  if (![between, ...parts.map((p) => p.value)].every(fits))
    return { error: `Temperatures go from ${min} to ${max}°, in steps of 0.5°.` };
  if (!parts.length) return { days: daysIn(words), points: [[0, between]] };
  const points = [];
  parts.forEach((p, i) => {
    points.push([p.from, p.value]);
    if (p.to < DAY && parts[i + 1]?.from !== p.to)
      points.push([p.to, between]);
  });
  // Up to midnight: without a change the value would hold until morning.
  if (parts.at(-1).to === DAY && parts[0].from > 0)
    points.unshift([0, between]);
  if (points.length > MAX_CHANGES)
    return {
      error: `That makes ${points.length} changes a day, the controller takes at most ${MAX_CHANGES}.`,
    };
  return { days: daysIn(words), points };
};
