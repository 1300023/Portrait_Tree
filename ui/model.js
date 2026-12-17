'use strict';
// WebGL display of the same XYZ surface used by the 3MF writer, in millimetres.
const decode64 = value => {
  const str = atob(value), bytes = new Uint8Array(str.length);
  for (let i=0; i<str.length; i++) bytes[i]=str.charCodeAt(i);
  return bytes.buffer;
};
class Viewer {
  constructor(canvas, compact=false) {
    this.canvas = canvas;
    this.compact = compact;
    const gl = this.gl = canvas.getContext("webgl2", {antialias:true,alpha:true,preserveDrawingBuffer:true});
    this.color = [1,.934,.825];
    this.light = -40;
    this.zoom = 1;
    this.home();
    if (!gl) return;
    const program = this.program = gl.createProgram();
    function shader(type, source) {
      const sh = gl.createShader(type);
      gl.shaderSource(sh,source);
      gl.compileShader(sh);
      if (!gl.getShaderParameter(sh,gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(sh));
      gl.attachShader(program,sh);
    }
    shader(gl.VERTEX_SHADER,`#version 300 es
      layout(location=0) in vec4 pos;
      layout(location=1) in vec3 n;
      layout(location=2) in vec2 risks;
      uniform float cut;
      uniform vec3 center;
      uniform vec2 angle;
      uniform vec2 scale;
      uniform vec2 shift;
      out vec3 normal;
      out vec3 v;
      out vec3 surface;
      out vec2 flags;
      out float occlusion;
      void main(){
        vec2 s=sin(angle),c=cos(angle);
        mat3 rx=mat3(1.,0.,0., 0.,c.x,s.x, 0.,-s.x,c.x);
        mat3 ry=mat3(c.y,0.,-s.y, 0.,1.,0., s.y,0.,c.y);
        mat3 rot=rx*ry;
        surface=vec3(pos.xy,min(cut,pos.z));
        flags=vec2(pos.z>cut+.0001?0.:risks.x,risks.y);
        v=rot*(surface-center);
        gl_Position=vec4(v.xy*scale+shift,-v.z/300.,1.);
        normal=rot*(pos.z>cut+.0001?vec3(0.,0.,1.):n);
        occlusion=pos.z>cut+.0001?1.:pos.w;
      }`);
    shader(gl.FRAGMENT_SHADER,`#version 300 es
      precision highp float;
      in vec3 normal;
      in vec3 v;
      in vec3 surface;
      in vec2 flags;
      in float occlusion;
      uniform vec3 color;
      uniform vec3 lamp;
      uniform bool walls;
      uniform bool highlight;
      uniform vec2 deposition;
      uniform float firstLayer;
      out vec4 pixel;
      void main() {
        vec3 N=walls?normalize(cross(dFdx(v),dFdy(v))):normalize(normal);
        float diffuse=max(0.,dot(N,lamp));
        float secondary=max(0.,dot(N,normalize(vec3(.85,-.35,.20))));
        float satin=pow(max(0.,dot(N,normalize(lamp+vec3(0.,0.,1.)))),18.);
        float ao=walls?1.:clamp(occlusion,0.,1.);
        float shade=.395+.72*diffuse+.108*secondary;
        vec3 lit=color*shade*(.31+.69*ao)+vec3(.105,.103,.096)*satin*ao;
        if(deposition.x>0.){
          float height=surface.z<firstLayer?surface.z/firstLayer:1.+(surface.z-firstLayer)/deposition.y;
          float dir=mod(floor(height+.5),2.)*2.-1.;
          float phase=walls?height:(surface.x+dir*surface.y)*.7071/deposition.x;
          float clarity=1.-smoothstep(.20,.64,fwidth(phase));
          lit*=1.-clarity*(.045+.048*cos(6.283185*phase));
          if(highlight){
            lit=mix(lit,vec3(1.,.51,.045),.85*smoothstep(.15,.80,flags.x));
            lit=mix(lit,vec3(.95,.11,.26),.91*smoothstep(.15,.80,flags.y));
          }
        }
        pixel=vec4(lit,1.);
      }`);
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program,gl.LINK_STATUS)) throw Error(gl.getProgramInfoLog(program));
    gl.useProgram(program);
    gl.enable(gl.DEPTH_TEST);
    gl.enable(gl.CULL_FACE);
    this.loc = name => gl.getUniformLocation(program,name);
    this.pos = gl.createBuffer();
    this.normals = gl.createBuffer();
    this.riskBuffer = gl.createBuffer();
    this.faces = gl.createBuffer();
    new ResizeObserver(()=>this.draw()).observe(canvas);
  }
  home() {
    this.rx=.105;
    this.ry=-.16;
    this.dx=this.dy=0;
  }
  clear() {
    this.dims=null;
    const gl=this.gl;
    if(!gl)return;
    for (const buf of [this.pos,this.normals]) {
      gl.bindBuffer(gl.ARRAY_BUFFER,buf);
      gl.bufferData(gl.ARRAY_BUFFER,0,gl.STATIC_DRAW);
    }
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,this.faces);
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,0,gl.STATIC_DRAW);
    gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
  }
  update(data) {
    if (!this.gl) throw Error("Нет поддержки WebGL. Можно перейти во вкладку «Вектор» и сохранить 3MF.");
    const gl=this.gl, p=new Float32Array(decode64(data.vertices)), f=new Uint32Array(decode64(data.faces));
    this.dims=data.dims;
    this.print=data.simulation||null;
    this.cut=100;
    this.top=data.top*3;
    this.end=f.length;
    const normal=new Float32Array(p.length/4*3);
    for(let i=0; i<this.top; i+=3) {
      const a=f[i]*4,b=f[i+1]*4,c=f[i+2]*4;
      const ux=p[b]-p[a],uy=p[b+1]-p[a+1],uz=p[b+2]-p[a+2];
      const vx=p[c]-p[a],vy=p[c+1]-p[a+1],vz=p[c+2]-p[a+2];
      const nx=uy*vz-uz*vy,ny=uz*vx-ux*vz,nz=ux*vy-uy*vx;
      for(let j=i;j<i+3;j++){
        const k=f[j]*3;
        normal[k]+=nx; normal[k+1]+=ny; normal[k+2]+=nz;
      }
    }
    function attribute(buf,data,slot,size) {
      gl.bindBuffer(gl.ARRAY_BUFFER,buf);
      gl.bufferData(gl.ARRAY_BUFFER,data,gl.STATIC_DRAW);
      gl.enableVertexAttribArray(slot);
      gl.vertexAttribPointer(slot,size,gl.FLOAT,false,0,0);
    }
    attribute(this.pos,p,0,4);
    attribute(this.normals,normal,1,3);
    if(data.risks){
      gl.bindBuffer(gl.ARRAY_BUFFER,this.riskBuffer);
      gl.bufferData(gl.ARRAY_BUFFER,new Uint8Array(decode64(data.risks)),gl.STATIC_DRAW);
      gl.vertexAttribPointer(2,2,gl.UNSIGNED_BYTE,true,0,0);
      gl.enableVertexAttribArray(2);
    }else{
      gl.disableVertexAttribArray(2);gl.vertexAttrib2f(2,0,0);
    }
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,this.faces);
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,f,gl.STATIC_DRAW);
    this.draw();
  }
  draw() {
    if (!this.dims||!this.gl) return;
    const c=this.canvas, gl=this.gl, loc=this.loc;
    const dpr=Math.min(2,window.devicePixelRatio || 1), w=c.clientWidth,h=c.clientHeight;
    if (!w||!h) return;
    if(c.width!==Math.round(w*dpr)||c.height!==Math.round(h*dpr)){
      c.width=Math.round(w*dpr); c.height=Math.round(h*dpr);
    }
    const [x,y,z]=this.dims;
    const s=(this.compact?Math.min((w-34)/x,(h-24)/y):Math.min((w-128)/x,(h-174)/y))*this.zoom;
    gl.viewport(0,0,c.width,c.height);
    gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
    gl.uniform3f(loc("center"),x/2,y/2,z/2);
    gl.uniform1f(loc("cut"),this.cut);
    gl.uniform2f(loc("deposition"),this.print?.nozzle||0,this.print?.layer||1);
    gl.uniform1f(loc("firstLayer"),this.print?.firstLayer||1);
    gl.uniform1i(loc("highlight"),this.highlight?1:0);
    gl.uniform2f(loc("angle"),this.rx,this.ry);
    gl.uniform2f(loc("scale"),2*s/w,2*s/h);
    gl.uniform2f(loc("shift"),2*this.dx/w,-2*this.dy/h);
    gl.uniform3fv(loc("color"),this.color);
    let a=this.light*Math.PI/180;
    gl.uniform3f(loc("lamp"),.774*Math.sin(a),.774*Math.cos(a),.633);
    gl.uniform1i(loc("walls"),0);
    gl.drawElements(gl.TRIANGLES,this.top,gl.UNSIGNED_INT,0);
    gl.uniform1i(loc("walls"),1);
    gl.drawElements(gl.TRIANGLES,this.end-this.top,gl.UNSIGNED_INT,this.top*4);
  }
}
