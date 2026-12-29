/** Overview example of the Hello World feature. */

export const createOverviewExample = ({ card, dot }) => () =>
  card(
    "Hello World",
    `<div class="ex-hello"><span class="chip on">Turn off</span>
      <p>${dot("info")} The switch is on</p>
      <p>${dot("info")} The binary sensor follows it</p></div>`,
  );
