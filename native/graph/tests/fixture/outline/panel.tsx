import React from "react";

type Props = { title: string };

export function Panel({ title }: Props) {
  return <div className="panel">{title}</div>;
}

export const Badge = (props: Props) => (
  <span>{props.title}</span>
);

export default class Board extends React.Component<Props> {
  render() {
    return <Panel title={this.props.title} />;
  }
}
