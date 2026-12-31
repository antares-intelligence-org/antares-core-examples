package gateway

import (
 "bytes"
 "crypto/sha256"
 "encoding/json"
 "fmt"
 "io"
 "net/http"
 "net/http/httptest"
 "strings"
 "testing"
 "time"

 "github.com/JuliusBrussee/caveman/engine"
 "github.com/JuliusBrussee/caveman/engine/ccr"
)

// No network or real model. Record the exact outgoing request bytes from the actual handler.
type radarCapture1743 struct { bodies [][]byte }
func (s *radarCapture1743) RoundTrip(r *http.Request) (*http.Response,error) {
 b,err:=io.ReadAll(r.Body);if err!=nil{return nil,err}
 s.bodies=append(s.bodies,b)
 return &http.Response{StatusCode:200,Header:http.Header{"Content-Type":{"application/json"}},Body:io.NopCloser(strings.NewReader(`{"id":"synthetic","status":"completed","output":[],"usage":{"input_tokens":1,"output_tokens":1}}`))},nil
}
func radarTool1743(chunk string,exit int,output string) string {
 // Preserve the actual Codex wrapper field order.
 b,_:=json.Marshal(struct{Chunk string `json:"chunk_id"`; Exit int `json:"exit_code"`; Output string `json:"output"`}{chunk,exit,output})
 return string(b)
}
func TestRadar1743Witness(t *testing.T) {
 var log strings.Builder
 for i:=0;i<140;i++ { fmt.Fprintf(&log,"INFO row %03d check passed\n",i) }
 common:=radarTool1743("same-long",0,log.String())
 before:=common+"\n"+radarTool1743("short1",0,"review approved")
 after:=common+"\n"+radarTool1743("short2",1,"SYNTHETIC_REVIEW_REVOKED")
 k1,k2:=engine.ExtractDedupComponents([]byte(before)),engine.ExtractDedupComponents([]byte(after))
 if bytes.Equal([]byte(before),[]byte(after)){t.Fatal("fixture failed")}
 t.Logf("source SHA before=%x after=%x; native key before=%x after=%x; key_equal=%v",sha256.Sum256([]byte(before)),sha256.Sum256([]byte(after)),sha256.Sum256(k1.Key),sha256.Sum256(k2.Key),bytes.Equal(k1.Key,k2.Key))
 st,err:=ccr.OpenMemory();if err!=nil{t.Fatal(err)};defer st.Close()
 upstream:=&radarCapture1743{}
 now:=time.Unix(1800000000,0)
 srv:=New(Config{Auth:stubAuth{rc:RequestContext{Label:"local",RuntimeMode:"compress"}},Sink:&captureSink{},ChatGPTUpstream:"https://synthetic.invalid/backend-api/codex",HTTPClient:&http.Client{Transport:upstream},Compressor:&passThroughStoreCompressor{store:st},PrefixCache:newMemPrefixCache(),RecoveryViaMCP:true,EpochCompact:epochModeTTLAware,EpochClock:func()time.Time{return now}})
 input:=[]any{map[string]any{"type":"message","role":"user","content":[]any{map[string]any{"type":"input_text","text":"check review outcome"}}}}
 for i,tool:=range []string{before,after}{
  id:=fmt.Sprintf("r%d",i)
  input=append(input,map[string]any{"type":"custom_tool_call","call_id":id,"name":"exec","input":"synthetic"},map[string]any{"type":"custom_tool_call_output","call_id":id,"output":[]any{map[string]any{"type":"input_text","text":tool}}})
  payload,_:=json.Marshal(map[string]any{"model":"gpt-6.2-sol","stream":true,"input":input})
  now=now.Add(10*time.Second)
  req:=httptest.NewRequest("POST","/chatgpt/responses",bytes.NewReader(payload));req.Header.Set("Authorization","Bearer synthetic");req.Header.Set("ChatGPT-Account-ID","synthetic");req.Header.Set("x-cave-session","synthetic")
  rr:=httptest.NewRecorder();srv.Handler().ServeHTTP(rr,req)
  if rr.Code!=200 {t.Fatalf("synthetic upstream status %d",rr.Code)}
 }
 if len(upstream.bodies)!=2 {t.Fatalf("expected two captures, got %d",len(upstream.bodies))}
 observed:=upstream.bodies[1]
 visible:=bytes.Contains(observed,[]byte("SYNTHETIC_REVIEW_REVOKED"))
 stub:=bytes.Contains(observed,[]byte("identical content"))
 t.Logf("request body bytes=%d SHA=%x; changed sibling visible=%v; identical stub=%v",len(observed),sha256.Sum256(observed),visible,stub)
 if !visible && stub && bytes.Equal(k1.Key,k2.Key){t.Log("CONFIRMED #1743: full source differs, native key collides and outgoing request omits changed sibling"); return}
 if visible {t.Log("Not reproduced: changed sibling visible");return}
 t.Fatal("inconclusive variant: changed sibling absent without expected stub")
}
