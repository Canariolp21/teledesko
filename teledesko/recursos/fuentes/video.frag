#version 440
// De YUV (BT.601, rango limitado) a RGB en la tarjeta gráfica.
layout(location = 0) in vec2 uv;
layout(location = 0) out vec4 color;
layout(binding = 0) uniform sampler2D planeY;
layout(binding = 1) uniform sampler2D planeU;
layout(binding = 2) uniform sampler2D planeV;
void main() {
    float y = 1.164384 * (texture(planeY, uv).r - 16.0 / 255.0);
    float u = texture(planeU, uv).r - 128.0 / 255.0;
    float v = texture(planeV, uv).r - 128.0 / 255.0;
    color = vec4(y + 1.596027 * v, y - 0.391762 * u - 0.812968 * v, y + 2.017232 * u, 1.0);
}
