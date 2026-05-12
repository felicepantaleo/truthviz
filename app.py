import pydot
import re
import time
from flask import Flask, render_template, jsonify

app = Flask(__name__)

# --- NEW: Add global variables to cache the parsed graph ---
CACHED_NODES = None
CACHED_EDGES = None

def parse_dot(file_path):
    print(f"[{time.strftime('%X')}] Starting to parse {file_path}...")
    start_time = time.time()
    
    # Read the .dot file using pydot
    graphs = pydot.graph_from_dot_file(file_path)
    if not graphs:
        print("[-] Error: No graphs found in the dot file.")
        return [], []
        
    graph = graphs[0]
    nodes = []
    edges = []
    
    raw_nodes = graph.get_nodes()
    raw_edges = graph.get_edges()
    print(f"[{time.strftime('%X')}] File read in {time.time() - start_time:.2f} seconds. Processing {len(raw_nodes)} nodes and {len(raw_edges)} edges...")
    
    process_start = time.time()
    
    # Process Nodes
    for node in raw_nodes:
        node_id = node.get_name().strip('"\'')
        
        # Skip Graphviz structural definitions
        if node_id in ('graph', 'node', 'edge', ''):
            continue
            
        label_raw = node.get('label') or ''
        label_raw = label_raw.strip('"\'').strip()
        
        # Remove Graphviz's outer < > tags for HTML labels
        if label_raw.startswith('<') and label_raw.endswith('>'):
            label_raw = label_raw[1:-1]
            
        # Extract a clean title (e.g., "1 GenVertex") for the graph nodes
        title_match = re.search(r'<B>(.*?)</B>', label_raw)
        title = title_match.group(1) if title_match else node_id
        
        # Extract physics properties
        pid_match = re.search(r'pid:\s*([^<]+)', label_raw)
        pid = pid_match.group(1).strip() if pid_match else ""
        
        status_match = re.search(r'status:\s*(\d+)', label_raw)
        status = int(status_match.group(1)) if status_match else -1
        
        node_type = 'particle'
        if 'GenVertex' in title:
            node_type = 'vertex'
        elif 'GenEvent' in title:
            node_type = 'event'

        # Clean up the HTML to make a readable plain-text tooltip for the graph hover
        hover_text = re.sub(r'</?(?:tr|TR)[^>]*>', '\n', label_raw) # Newline per table row
        hover_text = re.sub(r'<[^>]+>', ' ', hover_text) # Strip all other HTML tags
        hover_text = '\n'.join([line.strip() for line in hover_text.split('\n') if line.strip()])
        
        nodes.append({
            'id': node_id,
            'label': title,
            'pid': pid,
            'status': status,
            'node_type': node_type,
            'raw_html': label_raw,   # Keep raw table to render in the right-hand sidebar
            'hover_text': hover_text # Send clean text for the hover tooltip
        })
        
    # Process Edges
    for edge in raw_edges:
        edges.append({
            'from': edge.get_source().strip('"\''),
            'to': edge.get_destination().strip('"\'')
        })
        
    print(f"[{time.strftime('%X')}] Simplifying graph (bypassing 1-to-N GenVertices)...")
    
    # Map edges to quickly find parents and daughters
    in_edges_map = {n['id']: [] for n in nodes}
    out_edges_map = {n['id']: [] for n in nodes}
    for e in edges:
        if e['to'] in in_edges_map:
            in_edges_map[e['to']].append(e)
        if e['from'] in out_edges_map:
            out_edges_map[e['from']].append(e)

    vertices_to_remove = set()
    for n in nodes:
        # If vertex has exactly 1 parent particle, mark it to be bypassed
        if n.get('node_type') == 'vertex' and len(in_edges_map.get(n['id'], [])) == 1:
            # vertices_to_remove.add(n['id'])
            print(f"-> Marking vertex {n['id']} for removal (1 parent particle)")
            
    def get_ultimate_parent(v_id):
        # Walk up the tree in case multiple bypassed vertices are chained
        curr = v_id
        visited = set()
        while curr in vertices_to_remove and curr not in visited:
            visited.add(curr)
            curr = in_edges_map[curr][0]['from']
        return curr

    new_edges = []
    for v_id in vertices_to_remove:
        ultimate_parent = get_ultimate_parent(v_id)
        
        # Link the ultimate parent directly to all kept daughters of this vertex
        for out_e in out_edges_map.get(v_id, []):
            target = out_e['to']
            # Only add the edge if the target isn't also a removed vertex
            if target not in vertices_to_remove:
                new_edges.append({
                    'from': ultimate_parent,
                    'to': target
                })
                    
    # Rebuild final lists without the bypassed vertices
    final_nodes = [n for n in nodes if n['id'] not in vertices_to_remove]
    final_edges = [e for e in edges if e['from'] not in vertices_to_remove and e['to'] not in vertices_to_remove]
    final_edges.extend(new_edges)
    
    print(f"[{time.strftime('%X')}] Removed {len(vertices_to_remove)} redundant GenVertices.")
    print(f"[{time.strftime('%X')}] Ready to send {len(final_nodes)} nodes and {len(final_edges)} edges to the browser.")
    return final_nodes, final_edges

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/data')
def get_data():
    # --- NEW: Use the cache instead of reading the file every time ---
    global CACHED_NODES, CACHED_EDGES
    
    print(f"[{time.strftime('%X')}] Browser requested data...")
    
    if CACHED_NODES is None or CACHED_EDGES is None:
        print("-> Cache is empty. Loading and parsing file for the first time...")
        CACHED_NODES, CACHED_EDGES = parse_dot('truthgraph.dot')
    else:
        print("-> Serving data instantly from memory cache!")
        
    return jsonify({'nodes': CACHED_NODES, 'edges': CACHED_EDGES})

if __name__ == '__main__':
    print("=====================================================")
    print(" Starting Graph Server on http://127.0.0.1:5000")
    print("=====================================================")
    app.run(debug=True, port=5000)