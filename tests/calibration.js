// Generate two different test-camera observations of the demo face mesh.
// Rendered offscreen in the test window. No fixture images are saved.
window.cameraViews=async function(model){
  const c=document.createElement('canvas');c.width=c.height=640;
  const gl=c.getContext('webgl2',{preserveDrawingBuffer:true,antialias:true});
  const program=gl.createProgram();
  function shader(type,code){
    const sh=gl.createShader(type);
    gl.shaderSource(sh,code);gl.compileShader(sh);
    if(!gl.getShaderParameter(sh,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(sh));
    gl.attachShader(program,sh);
  }
  shader(gl.VERTEX_SHADER,`#version 300 es
    layout(location=0) in vec3 p;
    uniform vec2 size;
    uniform vec3 center;
    uniform float span;
    uniform float angle;
    out vec2 uv;
    void main(){
      vec3 local=(p-center)*1.44/span;
      uv=p.xy/size;
      float a=sin(angle),b=cos(angle);
      gl_Position=vec4(b*local.x+a*local.z,-local.y,0.65*(b*local.z-a*local.x),1.);
    }`);
  shader(gl.FRAGMENT_SHADER,`#version 300 es
    precision highp float;
    uniform sampler2D tex;
    in vec2 uv;
    out vec4 pixel;
    void main(){pixel=texture(tex,uv);}`);
  gl.linkProgram(program);gl.useProgram(program);
  const position=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,position);
  gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(model.xyz),gl.STATIC_DRAW);
  gl.enableVertexAttribArray(0);gl.vertexAttribPointer(0,3,gl.FLOAT,false,0,0);
  gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,gl.createBuffer());
  gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,new Uint16Array(model.faces),gl.STATIC_DRAW);
  gl.bindTexture(gl.TEXTURE_2D,gl.createTexture());
  const img=document.getElementById('original');
  await img.decode();
  gl.texImage2D(gl.TEXTURE_2D,0,gl.RGB,gl.RGB,gl.UNSIGNED_BYTE,img);
  gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR);
  const center=[],spans=[];
  for(let i=0;i<3;i++){
    const axis=model.xyz.filter((n,j)=>j%3===i);
    center.push((Math.min(...axis)+Math.max(...axis))/2);
    spans.push(Math.max(...axis)-Math.min(...axis));
  }
  gl.uniform3fv(gl.getUniformLocation(program,'center'),center);
  gl.uniform2f(gl.getUniformLocation(program,'size'),model.shape[1],model.shape[0]);
  gl.uniform1f(gl.getUniformLocation(program,'span'),Math.max(...spans));
  gl.enable(gl.DEPTH_TEST);gl.clearColor(.45,.44,.49,1);
  const angleFiles=[];
  for(const angle of [-.40,.43]){
    gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
    gl.uniform1f(gl.getUniformLocation(program,'angle'),angle);
    gl.drawElements(gl.TRIANGLES,model.faces.length,gl.UNSIGNED_SHORT,0);
    angleFiles.push({name:'Демо · камера '+(angleFiles.length+1),data:c.toDataURL('image/jpeg',.97).split(',')[1]});
  }
  await run('views',{angleFiles});
};
