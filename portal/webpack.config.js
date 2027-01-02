const path = require("node:path");
const HtmlWebpackPlugin = require("html-webpack-plugin");

/**
 * @param {unknown} _env
 * @param {{ mode?: string }} argv
 */
module.exports = (_env, argv) => ({
  entry: {
    main: "./src/index.js",
    // The page for testing a demo, without styles: public/test.html.
    test: "./src/test.js",
  },
  output: {
    path: path.resolve(__dirname, "dist"),
    filename: "[name].[contenthash].js",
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
      chunks: ["main"],
    }),
    new HtmlWebpackPlugin({
      template: "./public/test.html",
      filename: "test.html",
      title: "VigilanSee: test a demo",
      chunks: ["test"],
    }),
  ],
  devServer: {
    port: 3000,
    open: false,
  },
  // Source maps in development only, so they are not published with the site
  devtool: argv.mode === "production" ? false : "source-map",
});
