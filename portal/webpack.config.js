const path = require("node:path");
const HtmlWebpackPlugin = require("html-webpack-plugin");

/**
 * @param {unknown} _env
 * @param {{ mode?: string }} argv
 */
module.exports = (_env, argv) => ({
  entry: "./src/index.js",
  output: {
    path: path.resolve(__dirname, "dist"),
    filename: "bundle.[contenthash].js",
    clean: true,
  },
  module: {
    rules: [
      {
        test: /\.css$/,
        use: ["style-loader", "css-loader"],
      },
      {
        test: /\.(png|svg|jpe?g|gif|ico)$/,
        type: "asset/resource",
      },
    ],
  },
  plugins: [
    new HtmlWebpackPlugin({
      template: "./public/index.html",
      title: "VigilanSee Portal",
    }),
  ],
  devServer: {
    port: 3000,
    open: false,
  },
  // Source maps in development only, so they are not published with the site
  devtool: argv.mode === "production" ? false : "source-map",
});
