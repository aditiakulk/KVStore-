import { useState, useEffect, useCallback } from 'react'

// in the demo container the gateway serves this page, so same address.
// npm run dev is on its own port, so it needs the full url
const GATEWAY_URL = import.meta.env.DEV ? 'http://127.0.0.1:8000' : ''

export default function App() {
  const [op, setOp] = useState('GET')
  const [key, setKey] = useState('')
  const [value, setValue] = useState('')
  const [log, setLog] = useState([])
  const [nodes, setNodes] = useState([])
  const [pinged, setPinged] = useState(null)
  const [loading, setLoading] = useState(false)
  // null unless this is the demo server, so the kill buttons only show up there
  const [keyCounts, setKeyCounts] = useState(null)
  const [busy, setBusy] = useState(null)
  const [checkResult, setCheckResult] = useState(null)

  const refreshHealth = useCallback(async () => {
    try {
      const res = await fetch(`${GATEWAY_URL}/health`)
      const data = await res.json()
      setNodes(data.nodes)
      const keys = await fetch(`${GATEWAY_URL}/demo/keys`)
      setKeyCounts(keys.ok ? await keys.json() : null)
    } catch {
      setNodes([])
    }
  }, [])

  useEffect(() => {
    refreshHealth()
    const interval = setInterval(refreshHealth, 2000)
    return () => clearInterval(interval)
  }, [refreshHealth])

  const flashNode = (nodeAddr) => {
    setPinged(nodeAddr)
    setTimeout(() => setPinged(null), 600)
  }

  const pushLog = (entry) => {
    setLog((prev) => [entry, ...prev].slice(0, 100))
  }

  const demo = async (name, path, method = 'POST') => {
    setBusy(name)
    try {
      const res = await fetch(`${GATEWAY_URL}/demo/${path}`, { method })
      const data = await res.json()
      await refreshHealth()
      return res.ok ? data : null
    } catch {
      pushLog({ op: 'ERR', detail: 'gateway unreachable', node: '—', err: true })
      return null
    } finally {
      setBusy(null)
    }
  }

  const fill = async () => {
    setCheckResult(null)
    if (await demo('fill', 'fill')) pushLog({ op: 'SET', detail: '200 keys (demo0 to demo199)', node: 'all', err: false })
  }

  const check = async () => {
    const data = await demo('check', 'check', 'GET')
    if (data) setCheckResult(data)
  }

  const submit = async (e) => {
    e.preventDefault()
    if (!key) return
    setLoading(true)
    try {
      let res, data
      if (op === 'SET') {
        res = await fetch(`${GATEWAY_URL}/kv`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ key, value }),
        })
      } else if (op === 'GET') {
        res = await fetch(`${GATEWAY_URL}/kv/${encodeURIComponent(key)}`)
      } else {
        res = await fetch(`${GATEWAY_URL}/kv/${encodeURIComponent(key)}`, { method: 'DELETE' })
      }
      data = await res.json()

      if (res.ok) {
        const nodeTag = data.node || '—'
        if (data.node) flashNode(data.node)
        pushLog({
          op,
          detail:
            op === 'SET' ? `${key} = ${value}` :
            op === 'GET' ? `${key} → ${data.value}${data.failover ? ' (primary down, used the replica)' : ''}` :
            `${key} removed`,
          node: nodeTag,
          err: false,
        })
      } else {
        pushLog({ op, detail: data.detail || 'error', node: '—', err: true })
      }
    } catch {
      pushLog({ op, detail: 'gateway unreachable', node: '—', err: true })
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="app">
      <div className="header">
        <h1><span className="prompt">$</span> kv-store / cluster console</h1>
        <a className="subtitle" href="https://github.com/aditiakulk/KVStore-">code on github</a>
      </div>

      {keyCounts && (
        <div className="panel demo">
          <p className="panel-title"><span className="dot" />try it</p>
          <p className="demo-text">
            These are 3 real C++ nodes and every key is saved on 2 of them. Load some keys, kill a
            node, then read everything back.
          </p>
          <div className="demo-row">
            <button onClick={fill} disabled={!!busy}>{busy === 'fill' ? 'loading...' : '1. load 200 keys'}</button>
            <button
              onClick={() => demo('kill', `nodes/${nodes.find((n) => n.status === 'up').node}/kill`)}
              disabled={!!busy || !nodes.some((n) => n.status === 'up')}
            >
              2. kill a node
            </button>
            <button onClick={check} disabled={!!busy}>{busy === 'check' ? 'reading...' : '3. read them all back'}</button>
          </div>
          {checkResult && (
            <p className={`check ${checkResult.found === checkResult.total ? 'ok' : 'bad'}`}>
              {checkResult.found} of {checkResult.total} keys read back, {checkResult.failover} of them
              from the replica ({checkResult.ms_per_read}ms per read)
            </p>
          )}
        </div>
      )}

      <div className="layout">
        <div className="panel">
          <p className="panel-title"><span className="dot" />command</p>

          <form className="command-row" onSubmit={submit}>
            <select value={op} onChange={(e) => setOp(e.target.value)}>
              <option>GET</option>
              <option>SET</option>
              <option>DEL</option>
            </select>
            <input
              placeholder="key"
              value={key}
              onChange={(e) => setKey(e.target.value)}
            />
            {op === 'SET' && (
              <input
                placeholder="value"
                value={value}
                onChange={(e) => setValue(e.target.value)}
              />
            )}
            <button type="submit" disabled={loading || !key}>run</button>
          </form>

          <div className="log">
            {log.length === 0 && <div className="log-empty">no commands run yet</div>}
            {log.map((entry, i) => (
              <div className={`log-line ${entry.err ? 'err' : ''}`} key={i}>
                <span className="op">{entry.op}</span>
                <span className="detail">{entry.detail}</span>
                <span className="node-tag">{entry.node}</span>
              </div>
            ))}
          </div>

          <p className="hint">
            Goes to a FastAPI gateway, which finds the nodes that own the key on a hash ring and
            talks to them over TCP.
          </p>
        </div>

        <div className="panel">
          <p className="panel-title"><span className="dot" />cluster nodes</p>
          <div className="nodes-list">
            {nodes.length === 0 && <div className="log-empty">no nodes reachable</div>}
            {nodes.map((n) => (
              <div className="node-card" key={n.node}>
                <div className={`ping ${pinged === n.node ? 'active' : ''}`} />
                <span className="addr">
                  {n.node}
                  {keyCounts && n.status === 'up' && <small>{keyCounts[n.node] ?? 0} keys</small>}
                </span>
                <span className={`status ${n.status}`}>{n.status}</span>
                {keyCounts && (
                  <button
                    className="quiet"
                    disabled={!!busy}
                    onClick={() => demo('node', `nodes/${n.node}/${n.status === 'up' ? 'kill' : 'start'}`)}
                  >
                    {n.status === 'up' ? 'kill' : 'restart'}
                  </button>
                )}
              </div>
            ))}
          </div>
          <p className="hint">
            Nodes only keep data in memory, so a killed one comes back empty. The gateway notices
            and copies its keys back from the other nodes.
            {keyCounts && ' Killed nodes restart on their own after a minute.'}
          </p>
        </div>
      </div>
    </div>
  )
}
